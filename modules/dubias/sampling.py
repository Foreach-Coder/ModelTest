import math
from .bank import sdk
from common.connections.redaction import _redacted_upstream_text

class SamplingError(RuntimeError):
    pass

def api_config(snapshot, options):
    return dict(base_url=snapshot.config['base_url'], api_key=snapshot.config.get('api_key',''),
                api=snapshot.config['protocol'], model=options['model'], effort=options['reasoning_effort'],
                timeout=options['timeout'], stream=options['stream'], strict=False)

def sample(connections, context, challenge):
    snapshot, options = context['snapshot'], context['options']
    library = sdk()
    minimum = max(80, math.ceil(challenge['expected_count'] * .55))
    try:
        if snapshot.type == 'api':
            config = api_config(snapshot, options)
            library.build_request(config, challenge['prompt'])
            result = library.request_sample(config, challenge)
            if result.get('error'):
                raise SamplingError(result['error'])
            return dict(accepted=result['state'] in ('complete','truncated'), text=result['text'],
                        parsed_numbers=result['count'], minimum_numbers=minimum, state=result['state'])
        flags = dict(strict_completion=True, reject_tool_events=True, isolated_workspace=True, disable_tools=True)
        if snapshot.type == 'codex':
            flags.update(ignore_user_config=False, ephemeral=False)
        completion = connections.complete(snapshot, challenge['prompt'], model=options['model'] or None,
            reasoning_effort=options['reasoning_effort'] or None, timeout=options['timeout'], options=flags)
        numbers = library.parse_numbers(completion['text'])
        expected = challenge['expected_count']
        count = min(len(numbers), expected)
        text = ', '.join(map(str,numbers[:expected])) if len(numbers) >= expected else completion['text']
        return dict(accepted=count >= minimum, text=text, parsed_numbers=count, minimum_numbers=minimum,
            state='failed' if count < minimum else ('truncated' if len(numbers)>expected else 'complete'),
            transport_session_id=completion.get('transport_session_id'))
    except Exception as error:
        raise SamplingError(_redacted_upstream_text(str(error), snapshot.config.get('api_key',''))[:1000]) from error


def public_response(value, api_key):
    """Sanitize display data only; raw sampling/scoring values stay server-side."""
    if isinstance(value, str):
        return _redacted_upstream_text(value, api_key)
    if isinstance(value, dict):
        return {key: public_response(item, api_key)
                for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [public_response(item, api_key) for item in value]
    return value
