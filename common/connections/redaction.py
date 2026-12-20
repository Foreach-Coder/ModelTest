import re
import json

def _redacted_upstream_text(text: str, api_key: str) -> str:
    """Redact the complete diagnostic before any caller truncates its preview."""
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text)
    if api_key:
        for secret in (api_key, json.dumps(api_key)[1:-1],
                       json.dumps(api_key, ensure_ascii=False)[1:-1]):
            text = text.replace(secret, "[REDACTED]")
    text = re.sub(r'''(?i)\bBearer\s+[^\s,;"'<>]+''', "Bearer [REDACTED]", text)
    text = re.sub(r"(?i)\bBasic\s+[A-Za-z0-9+/=]+", "Basic [REDACTED]", text)
    text = re.sub(
        r'''(?i)(["']?\b(?:api[_-]?key|x[_-]api[_-]?key|access[_-]?token|'''
        r'''refresh[_-]?token|id[_-]?token|token|authorization|password|passwd|'''
        r'''client[_-]?secret|secret|cookie|set[_-]?cookie)["']?\s*[:=]\s*)'''
        r'''("(?:\\.|[^"\\])*(?:"|$)|'(?:\\.|[^'\\])*(?:'|$)|[^\s,;<>"']+)''',
        lambda match: match[1] + (
            match[2][0] + "[REDACTED]" + match[2][0]
            if match[2][0] in "\"'" else "[REDACTED]"
        ),
        text,
    )
    text = re.sub(r"\bsk-[A-Za-z0-9_-]+", "[REDACTED]", text)
    text = re.sub(r"[\x00-\x1f\x7f]", " ", text)
    return " ".join(text.split())


def _upstream_response_error(reason: str, response, body: bytes, api_key: str) -> str:
    status = getattr(response, "status", None)
    if type(status) is not int:
        status = "未知"
    headers = getattr(response, "headers", None)
    content_type = headers.get("Content-Type", "") if headers is not None else ""
    content_type = _redacted_upstream_text(str(content_type), api_key)[:120] or "未提供"
    preview = _redacted_upstream_text(body.decode("utf-8", errors="replace"), api_key)
    if len(preview) > 300:
        preview = preview[:300] + "…"
    return (
        f"HTTP {status}: {_redacted_upstream_text(reason, api_key)}；"
        f"Content-Type: {content_type}；响应开头：{preview or '空响应'}"
    )
