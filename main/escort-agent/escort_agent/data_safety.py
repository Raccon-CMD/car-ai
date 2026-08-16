import re
from typing import Any, Dict


SENSITIVE_KEY_FRAGMENTS = (
    "authorization",
    "api_key",
    "apikey",
    "access_key",
    "secret_key",
    "secret",
    "token",
    "password",
    "credential",
    "jwt",
    "identity",
    "id_card",
    "identity_card",
    "phone",
    "mobile",
    "personcode",
    "person_code",
    "officialphoto",
    "snapphoto",
    "badge",
)

LLM_CONTEXT_ALLOWLIST = {
    "event_type": "事件类型",
    "query_type": "查询类型",
    "un_number": "UN编号",
    "cas_number": "CAS号",
    "cargo_type": "货物类型",
    "location": "位置",
}

_JWT_RE = re.compile(r"[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}")
_AUTH_RE = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}")
_CREDENTIAL_RE = re.compile(
    r"(?i)\b(authorization|api[-_ ]?key|token|password|secret|jwt)\b\s*[:=：]\s*['\"]?[^\s,'\";，；]+"
)
_PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_IDENTITY_CARD_RE = re.compile(
    r"(?<!\d)\d{6}(?:18|19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"
)


def sanitize_for_trace(value: Any, *, max_depth: int = 6) -> Any:
    return _sanitize(value, key="", depth=0, max_depth=max_depth)


def llm_context_from_metadata(metadata: Dict[str, Any]) -> Dict[str, str]:
    context: Dict[str, str] = {}
    for key in LLM_CONTEXT_ALLOWLIST:
        value = (metadata or {}).get(key)
        if value in (None, ""):
            continue
        clean = sanitize_text(str(value))
        if not clean or clean == "***":
            continue
        context[key] = clean[:120]
    return context


def llm_context_labels() -> Dict[str, str]:
    return dict(LLM_CONTEXT_ALLOWLIST)


def sanitize_text(value: str) -> str:
    text = str(value or "")
    if _looks_like_secret(text):
        return "***"
    return _mask_sensitive_fragments(text)


def sensitive_text_reasons(value: str) -> list[str]:
    text = str(value or "")
    reasons = []
    checks = (
        ("credential", _AUTH_RE.search(text) or _CREDENTIAL_RE.search(text) or _JWT_RE.search(text)),
        ("phone", _PHONE_RE.search(text)),
        ("identity_card", _IDENTITY_CARD_RE.search(text)),
    )
    for reason, matched in checks:
        if matched:
            reasons.append(reason)
    return reasons


def is_sensitive_key(key: Any) -> bool:
    lowered = str(key or "").lower().replace("-", "_")
    return any(fragment in lowered for fragment in SENSITIVE_KEY_FRAGMENTS)


def _sanitize(value: Any, *, key: str, depth: int, max_depth: int) -> Any:
    if is_sensitive_key(key):
        return "***"
    if depth >= max_depth:
        return "***"
    if isinstance(value, dict):
        return {
            item_key: _sanitize(item_value, key=str(item_key), depth=depth + 1, max_depth=max_depth)
            for item_key, item_value in value.items()
        }
    if isinstance(value, list):
        return [_sanitize(item, key=key, depth=depth + 1, max_depth=max_depth) for item in value[:50]]
    if isinstance(value, tuple):
        return [_sanitize(item, key=key, depth=depth + 1, max_depth=max_depth) for item in value[:50]]
    if isinstance(value, str):
        return sanitize_text(value)
    return value


def _looks_like_secret(value: str) -> bool:
    text = value.strip()
    if not text:
        return False
    if text.lower().startswith(("bearer ", "basic ")):
        return True
    if re.fullmatch(r"[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}", text):
        return True
    return False


def _mask_sensitive_fragments(text: str) -> str:
    masked = _AUTH_RE.sub(lambda match: f"{match.group(1)} ***", text)
    masked = _CREDENTIAL_RE.sub(lambda match: f"{match.group(1)}=***", masked)
    masked = _JWT_RE.sub("***", masked)
    masked = _IDENTITY_CARD_RE.sub("***", masked)
    masked = _PHONE_RE.sub("***", masked)
    return masked
