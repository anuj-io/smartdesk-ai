"""Suggest an editable ticket draft from user turns without performing any writes."""

import re

from smartdesk.state import ChatMessage, Domain, TicketDraft


_REQUEST = re.compile(
    r"\b(?:(?:create|open|file|submit|raise|start|prepare)\s+"
    r"(?:(?:me|a|an|the|new|support|helpdesk|it|hr)\s+){0,5}"
    r"|(?:need|want|would\s+like)\s+"
    r"(?:(?:a|an|new|support|helpdesk|it|hr)\s+){0,5})ticket\b",
    re.I,
)
_CONNECTOR = re.compile(r"^\s*(?:for me\b\s*|(?:about|for|regarding|because|that|concerning)\b\s*|[:;,?.!-]\s*)", re.I)
_ASSENT = re.compile(
    r"^(?:(?:yes|yeah|yep|sure(?: thing)?|ok(?:ay)?)(?:[ ,]+(?:please|go ahead|please do))?|"
    r"go ahead(?: please)?|please do|sounds good|thanks|thank you|please|"
    r"can you help(?: me)?|help me)[.!\s,]*$", re.I
)
_FOLLOWUP = re.compile(
    r"^(?:how (?:long|soon|much|many|often|far)(?:\s+(?:will (?:it|that) take|does (?:it|that) take|in advance|is (?:it|that)|does (?:it|that) cost))?|"
    r"(?:what|how) about (?:that|it|this)|(?:is|does|can|will|would) (?:it|that|this)\b.*)[.!?\s]*$", re.I
)
_WORK = re.compile(
    r"\b(?:vpn|wi[ -]?fi|network|laptop|computer|monitor|screen|projector|printer|"
    r"software|password|mfa|sso|hardware|device|email|outlook|login|log in|internet|"
    r"mailbox|authenticator|phishing|repository|remote desktop|shared folder|shared drive|"
    r"browser|application|security update|badge|access|account|"
    r"hr|human resources|leave|vacation|pto|payroll|salary|benefits|sick|onboarding|"
    r"holiday|parental|compensation|employment|recruitment|payslip|pay|expense|"
    r"reimbursement|work from home|wfh|payday|tax|probation|harassment|conduct|"
    r"performance review|offboarding)\b", re.I
)
_PROBLEM = re.compile(
    r"\b(?:broken|failing|failed|crashing|crashes|flickering|flickers|outage|"
    r"error|issue|problem|not working|won['’]t (?:work|connect|open|start)|"
    r"can['’]t (?:access|connect|log in|sign in|open|start)|unable to)\b", re.I
)


def _clean(text: str) -> str:
    return " ".join(text.split()).strip()


def _topic_from_request(text: str) -> str | None:
    """Return the topic, an empty string for boilerplate, or None for a non-request."""
    match = _REQUEST.search(text)
    if not match:
        return None
    after = text[match.end():].strip()
    while _CONNECTOR.match(after):
        after = _CONNECTOR.sub("", after, count=1).strip()
    after = re.sub(
        r"^(?:please|me|this|that|it|(?:this|that|the|the above) (?:issue|problem))?"
        r"[.!?\s,]*$", "", after, flags=re.I,
    )
    if after and not _ASSENT.fullmatch(after):
        return after
    before = text[:match.start()].strip(" ,:;.!-")
    before = re.sub(r"(?:(?:\bplease|\bcan you|\bcould you)\s*)+$", "", before, flags=re.I).strip(" ,:;.!-")
    if re.fullmatch(r"(?:i (?:need|want|would like|have to)|i['’]d like|can i|could i)(?: to)?", before, re.I):
        return ""
    return "" if not before or _ASSENT.fullmatch(before) else before


def _description(messages: list[ChatMessage]) -> str:
    for message in reversed(messages):
        if message.get("role") != "user":
            continue
        text = _clean(message.get("content", ""))
        if not text or _ASSENT.fullmatch(text):
            continue
        topic = _topic_from_request(text)
        if topic is not None:
            if topic:
                return topic
            continue
        if _FOLLOWUP.fullmatch(text) and not _WORK.search(text):
            continue
        # Stop at a new substantive turn, even when it is outside helpdesk scope.
        # This prevents an unrelated older issue from becoming the draft.
        return text if _WORK.search(text) or _PROBLEM.search(text) else ""
    return ""


def suggest_draft(messages: list[ChatMessage], *, email: str = "", domain: Domain | None = None) -> TicketDraft:
    """Build a suggestion only. Identity and domain come exclusively from the caller."""
    description = _description(messages)
    summary = re.split(r"(?<=[.!?])\s+", description, maxsplit=1)[0].rstrip(".!?")
    if len(summary) > 100:
        summary = summary[:101].rsplit(" ", 1)[0] if " " in summary[:101] else summary[:100]
    if summary:
        summary = summary[0].upper() + summary[1:]
    return TicketDraft(employee_email=email, summary=summary, description=description, domain=domain)
