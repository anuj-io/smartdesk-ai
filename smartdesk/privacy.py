"""Best-effort redaction for model-bound text and JSON-like payloads.

This is a pattern-based safeguard, not a general PII detector. Names, addresses,
unlabelled identifiers, unusual phone formats, and encoded or obfuscated secrets
may require application-specific handling. Do not use it as an access control.
"""

import ipaddress
import json
import re
from urllib.parse import quote, quote_plus, unquote, unquote_plus, urlsplit, urlunsplit


_EMAIL = re.compile(r"(?<![\w.+-])[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9](?:[A-Z0-9.-]*[A-Z0-9])?\.[A-Z]{2,}(?![\w-])", re.I)
_IPV4 = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?!\w|\.\d)")
_IPV6 = re.compile(r"(?<![\w:])(?:[0-9a-fA-F]{0,4}:){2,7}[0-9a-fA-F:.]{0,39}(?![\w:])")
_SSN = re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")
_CARD = re.compile(
    r"(?<!\d)(?:\d{4}([ -])\d{4}\1\d{4}\1\d{4}(?:\1\d{1,3})?"
    r"|\d{4}[ -]\d{6}[ -]\d{5}|\d{13,19})(?!\d)"
)
_PHONE = re.compile(
    r"(?<![\w\d])(?:\+\d{1,3}[ .-]?(?:\(\d{1,4}\)|\d{1,4})"
    r"(?:[ .-]?\d){5,12}|(?:1[ .-]?)?(?:\(\d{3}\)|\d{3})"
    r"[ .-]?\d{3}[ .-]?\d{4})(?!\d)"
)
_AUTH = re.compile(r"\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+", re.I)
_TOKEN = re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{12,}|github_pat_[A-Za-z0-9_]{12,}|sk-[A-Za-z0-9_-]{12,}|AIza[A-Za-z0-9_-]{20,})")
_URL = re.compile(r"https?://[^\s<>\042']+", re.I)

# Restrict labels to explicit sensitive fields. Generic "id", source IDs and
# policy IDs remain available for citations.
_SECRET_KEYS = {
    "authorization", "proxyauthorization", "apikey", "accesstoken",
    "refreshtoken", "idtoken", "authtoken", "bearertoken", "token", "password", "passwd", "secret",
    "clientsecret", "credentials", "credential", "privatekey",
}
_ID_KEYS = {
    "employeeid", "employeenumber", "employeeno", "customerid", "userid",
    "accountid", "accountnumber", "bankaccount", "bankaccountnumber",
    "nationalid", "nationalidnumber", "passportnumber", "passportid",
    "taxid", "ssn", "socialsecuritynumber", "creditcard", "creditcardnumber",
    "debitcard", "debitcardnumber", "cardnumber", "paymentcard", "paymentcardnumber",
}
_CONTACT_KEYS = {"email", "emailaddress", "phone", "phonenumber", "mobile",
                 "mobilenumber", "ip", "ipaddress", "ipv4", "ipv6"}


def _key_name(key: str) -> str:
    return re.sub(r"[^a-z0-9]", "", key.lower())


def _sensitive_marker(key: str) -> str | None:
    name = _key_name(key)
    if name in _SECRET_KEYS:
        return "[REDACTED_TOKEN]"
    if name in _ID_KEYS:
        return "[REDACTED_IDENTIFIER]"
    if name in _CONTACT_KEYS:
        return "[REDACTED_CONTACT]"
    return None


# Also recognize explicitly labelled values in unstructured prose or fragments
# of JSON. Quoted values may contain spaces.
_LABELS = (
    r"(?:proxy[ _-]*authorization|authorization|api[ _-]*key|access[ _-]*token|"
    r"refresh[ _-]*token|id[ _-]*token|auth[ _-]*token|bearer[ _-]*token|client[ _-]*secret|private[ _-]*key|"
    r"password|passwd|secret|token|credentials?|"
    r"employee[ _-]*(?:id|number|no)|customer[ _-]*id|user[ _-]*id|account[ _-]*(?:id|number)|"
    r"bank[ _-]*account(?:[ _-]*number)?|national[ _-]*id(?:[ _-]*number)?|"
    r"passport[ _-]*(?:id|number)|tax[ _-]*id|ssn|social[ _-]*security[ _-]*number|"
    r"(?:credit|debit|payment)[ _-]*card(?:[ _-]*number)?|card[ _-]*number)"
)
_LABELLED = re.compile(
    rf"(?<![\w-])(?P<label>[\042']?{_LABELS}[\042']?\s*(?:[:=]|\bis\b)\s*)"
    r"(?P<value>\[REDACTED_[A-Z_]+\]|(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+|"
    r"\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'|[^\s,;\]}]+)", re.I
)


def _replace_label(match: re.Match) -> str:
    label = match["label"]
    key = re.split(r"[:=]|\bis\b", label, maxsplit=1, flags=re.I)[0].strip(" \"'")
    marker = _sensitive_marker(key) or "[REDACTED_IDENTIFIER]"
    value = match["value"]
    if value[0] in "\"'" and value[-1] == value[0]:
        marker = value[0] + marker + value[0]
    return label + marker


def _valid_ip(match: re.Match) -> str:
    candidate = match[0]
    # A final period can be sentence punctuation.
    value = candidate.rstrip(".")
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return candidate
    return "[REDACTED_IP]" + candidate[len(value):]


_TIME_KEYS = {"timestamp", "time", "unixtime", "epochtime", "timestampms",
              "createdat", "updatedat"}
_TIME_LABEL = re.compile(
    r"""(?:timestamp(?:[ _-]*ms)?|(?:unix|epoch)[ _-]*time|time|created[ _-]*at|updated[ _-]*at)"""
    r"""["']?\s*[:=]\s*["']?$""", re.I
)


def _epoch(value: str) -> bool:
    if not value.isascii() or not value.isdigit() or len(value) not in (10, 13):
        return False
    seconds = int(value) / (1000 if len(value) == 13 else 1)
    return 946684800 <= seconds <= 4102444800


def _keep_timestamp(match: re.Match, marker: str) -> str:
    value = match[0]
    if _epoch(value) and _TIME_LABEL.search(match.string[max(0, match.start() - 40):match.start()]):
        return value
    return marker


def _scrub_plain(text: str) -> str:
    text = _LABELLED.sub(_replace_label, text)
    text = _AUTH.sub(lambda m: m[1] + " [REDACTED_TOKEN]", text)
    text = _TOKEN.sub("[REDACTED_TOKEN]", text)
    text = _EMAIL.sub("[REDACTED_EMAIL]", text)
    text = _SSN.sub("[REDACTED_SSN]", text)
    text = _IPV6.sub(_valid_ip, text)
    text = _IPV4.sub(_valid_ip, text)
    text = _CARD.sub(lambda m: _keep_timestamp(m, "[REDACTED_CARD]"), text)

    def phone(match: re.Match) -> str:
        digits = re.sub(r"\D", "", match[0])
        return _keep_timestamp(match, "[REDACTED_PHONE]") if 10 <= len(digits) <= 15 else match[0]

    return _PHONE.sub(phone, text)


def _scrub_url(url: str) -> str:
    """Retain ordinary URLs while removing credentials and sensitive values."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
        port = parts.port
    except ValueError:
        return _scrub_plain(url)
    netloc = parts.netloc
    if "@" in netloc:
        netloc = "redacted-credentials@" + netloc.rsplit("@", 1)[1]
    if host:
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            netloc = "redacted-ip.invalid" + (f":{port}" if port is not None else "")
    decoded_path = unquote(parts.path)
    clean_path = _scrub_plain(decoded_path)
    path = parts.path if clean_path == decoded_path else quote(clean_path, safe="/:@!$&'()*+,;=-._~")
    fields = []
    for field in parts.query.split("&"):
        key, sep, value = field.partition("=")
        decoded = unquote_plus(value)
        marker = _sensitive_marker(unquote_plus(key))
        cleaned = marker if marker and value else _scrub_plain(decoded)
        fields.append(key + sep + (quote_plus(cleaned) if cleaned != decoded else value))
    fragment = _scrub_plain(unquote(parts.fragment))
    if fragment == unquote(parts.fragment):
        fragment = parts.fragment
    else:
        fragment = quote(fragment, safe="/?:@!$&'()*+,;=-._~")
    return urlunsplit((parts.scheme, netloc, path, "&".join(fields), fragment))


def scrub_text(text: str) -> str:
    """Redact common PII and secrets in plain text, preserving ordinary URLs."""
    result = []
    start = 0
    for match in _URL.finditer(text):
        result.append(_scrub_plain(text[start:match.start()]))
        # Keep common sentence punctuation outside the URL.
        url = match[0].rstrip(".,;!?")
        while url.endswith(")") and url.count(")") > url.count("("):
            url = url[:-1]
        result.append(_scrub_url(url))
        result.append(match[0][len(url):])
        start = match.end()
    result.append(_scrub_plain(text[start:]))
    return "".join(result)


def scrub_payload(value):
    """Return a scrubbed copy of JSON-like dictionaries, lists, tuples and strings."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            clean_key = scrub_text(key) if isinstance(key, str) else key
            marker = _sensitive_marker(key) if isinstance(key, str) else None
            if isinstance(key, str) and _key_name(key) in _TIME_KEYS and isinstance(item, str) and _epoch(item):
                result[clean_key] = item
            else:
                result[clean_key] = marker if marker and item is not None else scrub_payload(item)
        return result
    if isinstance(value, list):
        return [scrub_payload(item) for item in value]
    if isinstance(value, tuple):
        return tuple(scrub_payload(item) for item in value)
    if isinstance(value, str):
        return _scrub_content(value)
    return value


def _scrub_content(content):
    if isinstance(content, str):
        if content.lstrip().startswith(("{", "[")):
            try:
                parsed = json.loads(content)
            except (ValueError, RecursionError):
                pass
            else:
                cleaned = scrub_payload(parsed)
                if cleaned == parsed:
                    return content
                return json.dumps(cleaned, ensure_ascii=False)
        return scrub_text(content)
    return scrub_payload(content)


def scrub_model_messages(messages):
    """Scrub (role, content) messages while leaving trusted system prompts intact.

    JSON content strings are parsed before redaction and serialized only when
    changed. Roles and tuple/list message containers are retained.
    """
    cleaned = []
    for message in messages:
        role, content = message
        item = (role, content if role in ("system", "developer") else _scrub_content(content))
        cleaned.append(list(item) if isinstance(message, list) else item)
    return cleaned
