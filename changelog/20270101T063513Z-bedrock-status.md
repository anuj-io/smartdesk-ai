# Show Bedrock selection and reject invalid tool responses

The sidebar identifies Bedrock selection without claiming each call succeeded.
Unknown providers show an offline warning. Added missing and incorrect tool
tests and linked Bedrock setup in evals/README.md. All 166 tests passed with
uv run --locked --extra retrieval --extra bedrock python -m pytest -q dependencies.
The first live run completed with one rewrite error. Repeat evaluation in progress.
