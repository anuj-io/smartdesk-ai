import json

import pytest

from smartdesk.privacy import scrub_model_messages, scrub_payload, scrub_text


@pytest.mark.parametrize(
    ("text", "secret", "marker"),
    [
        ("Contact fictional.user@example.invalid.", "fictional.user@example.invalid", "[REDACTED_EMAIL]"),
        ("Call +1 (202) 555-0148.", "+1 (202) 555-0148", "[REDACTED_PHONE]"),
        ("Call 202-555-0148.", "202-555-0148", "[REDACTED_PHONE]"),
        ("Call +44 20 7946 0958.", "+44 20 7946 0958", "[REDACTED_PHONE]"),
        ("Host 192.0.2.7.", "192.0.2.7", "[REDACTED_IP]"),
        ("Host 2001:db8::1.", "2001:db8::1", "[REDACTED_IP]"),
        ("SSN 123-45-6789", "123-45-6789", "[REDACTED_SSN]"),
        ("Card 4111 1111 1111 1111", "4111 1111 1111 1111", "[REDACTED_CARD]"),
        ("Card 4111111111111111", "4111111111111111", "[REDACTED_CARD]"),
        ("Card 3782-822463-10005", "3782-822463-10005", "[REDACTED_CARD]"),
        ("Authorization: Bearer fictional-secret", "fictional-secret", "[REDACTED_TOKEN]"),
        ("Bearer fictional-secret", "fictional-secret", "[REDACTED_TOKEN]"),
        ("api_key = 'fictional secret'", "fictional secret", "[REDACTED_TOKEN]"),
        ("employee ID: EMP-FICTION", "EMP-FICTION", "[REDACTED_IDENTIFIER]"),
        ("passport number: TEST123", "TEST123", "[REDACTED_IDENTIFIER]"),
        ("ghp_abcdefghijklmnop", "ghp_abcdefghijklmnop", "[REDACTED_TOKEN]"),
    ],
)
def test_plain_text_redacts_supported_values(text, secret, marker):
    result = scrub_text(text)
    assert secret not in result
    assert marker in result


def test_preserves_policy_references_times_and_ordinary_urls():
    text = (
        "See IT-001 and HR-029 at 12:30:00 on 2027-01-01. "
        "https://example.invalid/policies/IT-001?source=HR-029#section"
    )
    assert scrub_text(text) == text


def test_sanitizes_url_credentials_host_query_and_encoded_values():
    text = (
        "https://fictional:password@192.0.2.7:8443/path/"
        "user%40example.invalid?access_token=fake-secret&source=IT-001"
    )
    result = scrub_text(text)
    for secret in ("fictional", "password", "192.0.2.7", "user%40", "fake-secret"):
        assert secret not in result
    assert "source=IT-001" in result
    assert "8443" in result


def test_payload_recurses_and_does_not_mutate_input():
    payload = {
        "source_ids": ["IT-001", "HR-029"],
        "timestamp": "2027-01-01T12:30:00Z",
        "employeeId": "EMP-FICTION",
        "nested": [{"access_token": "fake-secret", "note": "user@example.invalid"}],
        "count": 3,
        "empty": None,
    }
    result = scrub_payload(payload)
    assert result["source_ids"] == payload["source_ids"]
    assert result["timestamp"] == payload["timestamp"]
    assert result["employeeId"] == "[REDACTED_IDENTIFIER]"
    assert result["nested"][0] == {
        "access_token": "[REDACTED_TOKEN]",
        "note": "[REDACTED_EMAIL]",
    }
    assert result["count"] == 3 and result["empty"] is None
    assert payload["employeeId"] == "EMP-FICTION"
    assert payload["nested"][0]["access_token"] == "fake-secret"


def test_model_messages_keep_system_and_parse_json_content():
    system = "Trusted prompt mentioning user@example.invalid and IT-001."
    content = json.dumps({
        "messages": [{"role": "user", "content": "Contact user@example.invalid"}],
        "passages": [{"id": "IT-001", "answer": "See policy."}],
        "employee_id": "EMP-FICTION",
    })
    messages = [("system", system), ("human", content)]
    cleaned = scrub_model_messages(messages)
    assert cleaned[0] == messages[0]
    role, data = cleaned[1]
    assert role == "human"
    parsed = json.loads(data)
    assert parsed["messages"][0]["content"] == "Contact [REDACTED_EMAIL]"
    assert parsed["passages"][0]["id"] == "IT-001"
    assert parsed["employee_id"] == "[REDACTED_IDENTIFIER]"
    assert messages[1][1] == content


def test_preserves_unchanged_json_and_handles_structured_content():
    content = '{ "source_ids" : ["IT-001"] }'
    messages = [("human", content), ["human", {"phone": "202-555-0148"}]]
    cleaned = scrub_model_messages(messages)
    assert cleaned[0] == ("human", content)
    assert cleaned[1] == ["human", {"phone": "[REDACTED_CONTACT]"}]


def test_nested_json_strings_and_plain_text_fragments():
    result = scrub_payload({"content": '{"employee_id": "EMP-FICTION", "id": "HR-029"}'})
    assert json.loads(result["content"]) == {"employee_id": "[REDACTED_IDENTIFIER]", "id": "HR-029"}
    text = scrub_text('Unclosed fragment: "employee_id": "EMP-FICTION"')
    assert "EMP-FICTION" not in text


def test_redaction_is_stable_when_applied_twice():
    text = (
        "Authorization: Bearer fictional-secret; employee ID: EMP-FICTION; "
        "user@example.invalid 192.0.2.7"
    )
    cleaned = scrub_text(text)
    assert scrub_text(cleaned) == cleaned
