"""Single-request HTTP transports; no business retries or algorithm dependencies."""
import json
import subprocess
import sys
from pathlib import Path
from .cancellation import check_cancelled, communicate, CompletionCancelledError
from .errors import CompletionFailureDetails, StructuredCompletionError
import urllib.request
import urllib.error
from urllib.parse import quote
from .redaction import _redacted_upstream_text, _upstream_response_error

def request_json(url, key, *, body=None, protocol='chat_completions', timeout=30, cancel_event=None):
    check_cancelled(cancel_event)
    if cancel_event is not None:
        return _request_in_worker(url, key, body, protocol, timeout, cancel_event)
    headers = {'Accept': 'application/json', 'Content-Type': 'application/json', 'User-Agent': 'ModelTest/1'}
    if protocol == 'messages':
        headers.update({'x-api-key': key, 'anthropic-version': '2023-06-01'})
    elif protocol == 'gemini':
        headers['x-goog-api-key'] = key
    else:
        headers['Authorization'] = 'Bearer ' + key
    request = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode('utf-8'), headers=headers, method='GET' if body is None else 'POST')
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read()
            try:
                value = json.loads(data.decode('utf-8'))
                if not isinstance(value, dict) or value.get('error'):
                    raise ValueError('上游 JSON 格式无效或包含错误')
                return value
            except (ValueError, UnicodeError) as error:
                raise RuntimeError(_upstream_response_error(str(error), response, data, key)) from error
    except urllib.error.HTTPError as error:
        try:
            data = error.read()
        finally:
            error.close()
        raise RuntimeError(_upstream_response_error(str(error.reason), error, data, key)) from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise RuntimeError(_redacted_upstream_text(str(error), key)) from error

def root_url(snapshot):
    base=snapshot.config['base_url'].rstrip('/')
    for suffix in ('/chat/completions','/responses','/messages'):
        if base.endswith(suffix): base=base[:-len(suffix)]
    if snapshot.config['protocol']=='gemini':
        return base if base.endswith(('/v1','/v1beta')) else base+'/v1beta'
    return base if base.endswith('/v1') else base+'/v1'

def list_models(snapshot):
    payload=request_json(root_url(snapshot)+'/models',snapshot.config.get('api_key',''),protocol=snapshot.config['protocol'])
    entries=payload.get('models' if snapshot.config['protocol']=='gemini' else 'data')
    if not isinstance(entries,list): raise RuntimeError('上游模型目录格式无效')
    result=[]; seen=set()
    for entry in entries:
        if not isinstance(entry,dict): continue
        identifier=entry.get('id') or entry.get('name','').removeprefix('models/')
        if not isinstance(identifier,str) or not identifier or identifier in seen: continue
        seen.add(identifier); result.append({'id':identifier,'label':str(entry.get('displayName') or entry.get('display_name') or identifier)})
    return result

def complete(snapshot, prompt, *, model, reasoning_effort, timeout, temperature, cancel_event=None):
    protocol = snapshot.config['protocol']
    root = root_url(snapshot)
    if protocol == 'chat_completions':
        url = root + '/chat/completions'
        body = {'model': model, 'messages': [{'role': 'user', 'content': prompt}]}
        if reasoning_effort:
            body['reasoning_effort'] = reasoning_effort
    elif protocol == 'messages':
        url = root + '/messages'
        body = {'model': model, 'max_tokens': 4096, 'messages': [{'role': 'user', 'content': prompt}]}
    elif protocol == 'responses':
        url = root + '/responses'
        body = {'model': model, 'input': prompt}
        if reasoning_effort:
            body['reasoning'] = {'effort': reasoning_effort}
    else:
        url = root + '/models/' + quote(model.removeprefix('models/'), safe='') + ':generateContent'
        body = {'contents': [{'role': 'user', 'parts': [{'text': prompt}]}]}
    if temperature is not None:
        if protocol == 'gemini':
            body['generationConfig'] = {'temperature': temperature}
        else:
            body['temperature'] = temperature
    payload = request_json(url, snapshot.config.get('api_key', ''), body=body, protocol=protocol, timeout=timeout, **{} if cancel_event is None else {'cancel_event': cancel_event})
    if protocol in ('chat_completions', 'messages'):
        api_format = 'anthropic' if protocol == 'messages' else 'openai'
        usage = _available_usage(_completion_usage(payload, api_format))
        try:
            text = _completion_text(payload, api_format, strict=True)
        except RuntimeError as error:
            raise StructuredCompletionError(str(error), details=CompletionFailureDetails(text=_partial_completion_text(payload, api_format), usage=usage)) from error
        return {'text': text, 'usage': usage}
    try:
        if protocol == 'chat_completions':
            choice = payload['choices'][0]
            content = choice['message']['content']
            text = content if isinstance(content, str) else ''.join((p.get('text', '') for p in content if p.get('type') == 'text'))
        elif protocol == 'messages':
            text = ''.join((p.get('text', '') for p in payload['content'] if p.get('type') == 'text'))
        elif protocol == 'responses':
            text = ''.join((p.get('text', '') for item in payload.get('output', []) for p in item.get('content', []) if p.get('type') == 'output_text')) or payload.get('output_text', '')
        else:
            text = ''.join((p.get('text', '') for p in payload['candidates'][0]['content']['parts'] if not p.get('thought')))
    except (KeyError, IndexError, TypeError, AttributeError) as error:
        raise RuntimeError('上游响应缺少有效文本') from error
    if not isinstance(text, str) or not text.strip():
        raise RuntimeError('上游响应缺少有效文本')
    raw = payload.get('usageMetadata' if protocol == 'gemini' else 'usage')
    usage = None
    if isinstance(raw, dict):

        def count(*keys):
            for key in keys:
                value = raw.get(key)
                if type(value) is int and value >= 0:
                    return value
            return None
        usage = {'input_tokens': count('input_tokens', 'prompt_tokens', 'promptTokenCount'), 'output_tokens': count('output_tokens', 'completion_tokens', 'candidatesTokenCount'), 'cached_input_tokens': count('cache_read_input_tokens', 'cachedContentTokenCount'), 'reasoning_tokens': count('thoughtsTokenCount')}
        for group, key in [('prompt_tokens_details', 'cached_tokens'), ('input_tokens_details', 'cached_tokens')]:
            if isinstance(raw.get(group), dict):
                usage['cached_input_tokens'] = raw[group].get(key)
        for group in ('completion_tokens_details', 'output_tokens_details'):
            if isinstance(raw.get(group), dict):
                usage['reasoning_tokens'] = raw[group].get('reasoning_tokens')
        if all((v is None for v in usage.values())):
            usage = None
    failure = None
    if protocol == 'responses' and payload.get('status') not in (None, 'completed'):
        failure = f"Responses 未正常完成（{payload.get('status')}）"
    if protocol == 'gemini':
        finish = payload['candidates'][0].get('finishReason')
        if finish not in (None, 'STOP'):
            failure = f'Gemini 未正常完成（{finish}）'
    if failure:
        raise StructuredCompletionError(failure, details=CompletionFailureDetails(text=text or None, usage=usage))
    return {'text': text, 'usage': usage}


def _completion_text(payload: dict, api_format: str, strict: bool = False) -> str:
    if strict:
        try:
            return _completion_text_checked(payload, api_format, strict=True)
        except (KeyError, IndexError, TypeError, AttributeError) as error:
            raise RuntimeError("上游接口未返回可用回答结构") from error
    return _completion_text_checked(payload, api_format)

def _completion_text_checked(payload: dict, api_format: str, strict: bool = False) -> str:
    if api_format == "anthropic":
        content = "".join(
            block.get("text", "")
            for block in payload["content"]
            if block.get("type") == "text"
        )
        stop_reason = payload.get("stop_reason")
        if stop_reason == "refusal":
            raise RuntimeError("模型拒绝生成")
        if stop_reason == "max_tokens":
            raise RuntimeError("回答因 max_tokens 截断")
    else:
        choice = payload["choices"][0]
        if strict and choice["message"].get("refusal"):
            raise RuntimeError("模型拒绝生成")
        content = choice["message"]["content"]
        if isinstance(content, list):
            content = "".join(part.get("text", "") for part in content)
        if choice.get("finish_reason") in {"length", "content_filter"}:
            raise RuntimeError(f"回答未正常完成（{choice['finish_reason']}）")
    if strict and (not isinstance(content, str) or not content.strip()):
        raise RuntimeError("上游接口未返回非空回答")
    return str(content)

def _token_count(value: object) -> int | None:
    return value if type(value) is int and value >= 0 else None

def _completion_usage(payload: dict, api_format: str) -> dict[str, int | None]:
    usage = payload.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    if api_format == "anthropic":
        input_tokens = _token_count(usage.get("input_tokens"))
        if input_tokens is not None:
            for field in ("cache_creation_input_tokens", "cache_read_input_tokens"):
                cached = _token_count(usage.get(field))
                if cached is not None:
                    input_tokens += cached
        return {
            "input_tokens": input_tokens,
            "output_tokens": _token_count(usage.get("output_tokens")),
            "reasoning_tokens": None,
        }
    details = usage.get("completion_tokens_details")
    details = details if isinstance(details, dict) else {}
    return {
        "input_tokens": _token_count(usage.get("prompt_tokens")),
        "output_tokens": _token_count(usage.get("completion_tokens")),
        "reasoning_tokens": _token_count(details.get("reasoning_tokens")),
    }

def _partial_completion_text(payload: object, api_format: str) -> str | None:
    """Extract transport-provided text without treating completion state as success."""
    if not isinstance(payload, dict):
        return None
    try:
        if api_format == "anthropic":
            blocks = payload.get("content")
            if not isinstance(blocks, list):
                return None
            text = "".join(
                value
                for block in blocks
                if isinstance(block, dict) and block.get("type") == "text"
                and isinstance((value := block.get("text")), str)
            )
        else:
            choices = payload.get("choices")
            if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                return None
            message = choices[0].get("message")
            if not isinstance(message, dict):
                return None
            content = message.get("content")
            if isinstance(content, list):
                text = "".join(
                    value
                    for part in content
                    if isinstance(part, dict) and isinstance((value := part.get("text")), str)
                )
            elif isinstance(content, str):
                text = content
            else:
                return None
    except (KeyError, IndexError, TypeError, AttributeError):
        return None
    return text if text.strip() else None

def _available_usage(usage: dict[str, int | None]) -> dict[str, int | None] | None:
    return usage if any(value is not None for value in usage.values()) else None


def _request_in_worker(url, key, body, protocol, timeout, cancel_event):
    """A disposable HTTP process lets cancellation reclaim blocked local sockets.

    Secrets travel only through stdin; no retry occurs. Killing the local worker
    does not establish that the upstream provider stopped generation or billing.
    """
    from .codex import _terminate_process_tree
    check_cancelled(cancel_event)
    process = subprocess.Popen(
        [sys.executable, '-m', 'common.connections.http_worker'],
        cwd=Path(__file__).resolve().parents[2],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding='utf-8',
    )
    payload = json.dumps({'url': url, 'key': key, 'body': body,
                          'protocol': protocol, 'timeout': timeout})
    try:
        stdout, stderr = communicate(process, payload, timeout, cancel_event)
    except CompletionCancelledError:
        _terminate_process_tree(process)
        raise
    except (subprocess.SubprocessError, OSError, UnicodeError) as error:
        _terminate_process_tree(process)
        raise RuntimeError(_redacted_upstream_text(str(error), key)) from error
    try:
        result = json.loads(stdout)
    except ValueError as error:
        raise RuntimeError('HTTP 请求进程未返回有效结果') from error
    if process.returncode or 'error' in result:
        raise RuntimeError(_redacted_upstream_text(result.get('error', stderr), key))
    return result['payload']
