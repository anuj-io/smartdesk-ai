"""Bedrock Chat Completions with temporary AWS credentials and forced tools."""

import json
import re

import httpx
from langchain_core.runnables import RunnableLambda
from langchain_core.utils.function_calling import convert_to_openai_tool


class BedrockModel:
    def __init__(self, settings):
        if not re.fullmatch(r"[a-z]{2}-[a-z]+-\d+", settings.aws_region):
            raise ValueError("Invalid AWS region")
        self.region = settings.aws_region
        self.url = f"https://bedrock-runtime.{self.region}.amazonaws.com/openai/v1/chat/completions"
        self.model = settings.bedrock_model
        self.token = settings.bedrock_token
        self.credentials = None
        if not self.token:
            try:
                import boto3
            except ImportError as exc:
                raise RuntimeError("Install the bedrock extra for AWS session signing") from exc
            self.credentials = boto3.Session(region_name=self.region).get_credentials()
            if self.credentials is None:
                raise RuntimeError("Bedrock requires an AWS session or AWS_BEARER_TOKEN_BEDROCK")

    def _headers(self, body):
        headers = {"Content-Type": "application/json"}
        if self.token:
            return {**headers, "Authorization": f"Bearer {self.token}"}
        from botocore.auth import SigV4Auth
        from botocore.awsrequest import AWSRequest

        request = AWSRequest(method="POST", url=self.url, data=body, headers=headers)
        SigV4Auth(self.credentials.get_frozen_credentials(), "bedrock", self.region).add_auth(request)
        return dict(request.headers)

    def with_structured_output(self, schema, *, method):
        if method != "function_calling":
            raise ValueError("Bedrock requires function_calling")
        tool = convert_to_openai_tool(schema)
        name = tool["function"]["name"]

        def invoke(messages):
            body = json.dumps({
                "model": self.model, "temperature": 0, "max_tokens": 1536,
                "messages": [{"role": "user" if role == "human" else role, "content": text}
                             for role, text in messages],
                "tools": [tool],
                "tool_choice": {"type": "function", "function": {"name": name}},
            }).encode()
            response = httpx.post(self.url, headers=self._headers(body), content=body, timeout=30)
            response.raise_for_status()
            calls = response.json()["choices"][0]["message"]["tool_calls"]
            if len(calls) != 1 or calls[0]["function"]["name"] != name:
                raise ValueError("Unexpected Bedrock tool selection")
            return schema.model_validate_json(calls[0]["function"]["arguments"])

        return RunnableLambda(invoke)
