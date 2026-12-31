# Scrub personal data and secrets before model requests

Structured calls redact common contact details, labeled IDs, account secrets
and payment or government identifier patterns from model input. The policy
catalog and citation IDs remain usable. The recognizer is pattern based.
Names and context that could identify a person still need manual review.
Local ticket drafting and ownership use the existing local conversation data.
Privacy and provider dispatch tests passed in the integrated suite.
