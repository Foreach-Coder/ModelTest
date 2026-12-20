"""Execution results and recursive diagnostic redaction."""
import math
import json
import re
import subprocess

def redact_text(text, api_key):
    """Redact the complete diagnostic before any caller truncates its preview."""
    if text is None:
        return None
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text)
    if api_key:
        for secret in (
            api_key,
            json.dumps(api_key)[1:-1],
            json.dumps(api_key, ensure_ascii=False)[1:-1],
        ):
            text = text.replace(secret, "[REDACTED]")
    text = re.sub(r"""(?i)\bBearer\s+[^\s,;"'<>]+""", "Bearer [REDACTED]", text)
    text = re.sub(r"(?i)\bBasic\s+[A-Za-z0-9+/=]+", "Basic [REDACTED]", text)
    text = re.sub(
        r"""(?i)(["']?\b(?:api[_-]?key|x[_-]api[_-]?key|access[_-]?token|"""
        r"""refresh[_-]?token|id[_-]?token|token|authorization|password|passwd|"""
        r"""client[_-]?secret|secret|cookie|set[_-]?cookie)["']?\s*[:=]\s*)"""
        r"""("(?:\\.|[^"\\])*(?:"|$)|'(?:\\.|[^'\\])*(?:'|$)|[^\s,;<>"']+)""",
        lambda match: (
            match[1]
            + (
                match[2][0] + "[REDACTED]" + match[2][0]
                if match[2][0] in "\"'"
                else "[REDACTED]"
            )
        ),
        text,
    )
    text = re.sub(r"\bsk-[A-Za-z0-9_-]+", "[REDACTED]", text)
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)


def redact(value, secret):
    if isinstance(value, str): return redact_text(value, secret)
    if isinstance(value, dict): return {redact_text(k, secret) if isinstance(k, str) else k: redact(v, secret) for k, v in value.items()}
    if isinstance(value, (list, tuple)): return [redact(v, secret) for v in value]
    return value


def is_timeout(error):
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, (TimeoutError, subprocess.TimeoutExpired)): return True
        reason = getattr(error, 'reason', None)
        error = reason if isinstance(reason, BaseException) else error.__cause__ or error.__context__
    return False


def build_result(question, text, usage, elapsed_seconds):
    tokens = usage.get('output_tokens') if isinstance(usage, dict) else None
    tps = tokens / elapsed_seconds if type(tokens) is int and tokens >= 0 and type(elapsed_seconds) in (int, float) and elapsed_seconds > 0 and math.isfinite(elapsed_seconds) else None
    result = dict(question_id=question.question_id, answer=text, usage=usage,
                  elapsed_seconds=elapsed_seconds, tps=tps, error=None,
                  execution_status='completed', final_answer=None, grading_reason=None)
    try:
        grading = question.grade(text)
        if grading.status not in ('correct', 'incorrect', 'ungraded'):
            raise ValueError('判题结果状态无效')
        if grading.grading_reason is not None and not isinstance(grading.grading_reason, str):
            raise ValueError('判题原因格式无效')
        # Normalize JSON-compatible containers before Flask sorts response keys.
        final_answer = json.loads(json.dumps(grading.final_answer, allow_nan=False))
        result.update(status=grading.status, grading_status=grading.status,
                      final_answer=final_answer, grading_reason=grading.grading_reason)
    except Exception as error:
        result.update(status='grading_error', grading_status='error', error=str(error))
    return result


def failed_result(question, error, elapsed_seconds):
    details = getattr(error, 'details', None)
    timeout = is_timeout(error)
    return dict(question_id=question.question_id, status='timeout' if timeout else 'error',
                execution_status='timeout' if timeout else 'failed', grading_status=None,
                answer=getattr(details, 'text', None), usage=getattr(details, 'usage', None),
                final_answer=None, grading_reason=None, elapsed_seconds=elapsed_seconds,
                tps=None, error=str(error))


def redact_result(result, secret):
    # Protocol fields must remain stable even when a credential equals an enum/key.
    output = dict(result)
    for field in ('answer', 'final_answer', 'grading_reason', 'error'):
        output[field] = redact(output.get(field), secret)
    if isinstance(output.get('usage'), dict):
        output['usage'] = {key: redact(value, secret) for key, value in output['usage'].items()}
    return output
