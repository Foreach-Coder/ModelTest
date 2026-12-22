"""Read desktop model/provider data without loading desktop plugins or executing YAML tags."""
from collections.abc import Mapping
import re

import yaml


EFFORTS = ('off', 'minimal', 'low', 'medium', 'high', 'max', 'xhigh')
MODEL_PATTERN = re.compile(r'[A-Za-z0-9._/-]{1,128}')
_PROVIDER_PLUGIN = '@deepseek-ai/dsh-llm-pi-ai/provider'
_UNSUPPORTED = object()


class _DesktopLoader(yaml.SafeLoader):
    pass


# DSH uses YAML 1.2: `off` is a reasoning level, not a boolean. Avoid implicit
# date objects as well; configuration must survive a plain-data round trip.
_DesktopLoader.yaml_implicit_resolvers = {
    key: [(tag, regex) for tag, regex in values
          if tag not in ('tag:yaml.org,2002:bool', 'tag:yaml.org,2002:timestamp')]
    for key, values in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_DesktopLoader.add_implicit_resolver('tag:yaml.org,2002:bool',
                                    re.compile(r'^(?:true|True|TRUE|false|False|FALSE)$'), list('tTfF'))
# Unrelated desktop settings may contain !!js. Never evaluate or carry these
# tags; reject them only when they occur in the selected configuration.
_DesktopLoader.add_constructor(None, lambda loader, node: _UNSUPPORTED)


def plain_data(value, depth=0):
    """Thaw a snapshot, rejecting executable tags, cycles and unsupported values."""
    if depth > 40:
        raise ValueError('DSH provider 配置嵌套过深或存在循环引用')
    if isinstance(value, Mapping):
        if any(not isinstance(key, str) for key in value):
            raise ValueError('DSH provider 配置字段名必须是文本')
        return {key: plain_data(item, depth + 1) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [plain_data(item, depth + 1) for item in value]
    if value is None or type(value) in (str, bool, int, float):
        return value
    raise ValueError('DSH provider 配置包含不支持的动态表达式或数据类型')


def _desktop_rows(home):
    try:
        text = (home / 'profiles/desktop/cordis.patch.yml').read_text(encoding='utf-8')
    except FileNotFoundError:
        return []
    except (OSError, UnicodeError):
        raise ValueError('无法读取 DSH 桌面版配置，请检查文件权限和编码') from None
    try:
        patches = yaml.load(text, Loader=_DesktopLoader)
    except (yaml.YAMLError, RecursionError):
        # Parser exceptions contain source excerpts, which may contain secrets.
        raise ValueError('DSH 桌面版配置格式无效，请检查 cordis.patch.yml') from None
    if patches is None:
        return []
    if not isinstance(patches, list):
        raise ValueError('DSH 桌面版配置必须是 YAML 列表')
    rows = {}
    for patch in patches:
        if not isinstance(patch, dict):
            continue
        candidates = [patch]
        if isinstance(patch.get('insert'), list):
            candidates += patch['insert']
        for row in candidates:
            if isinstance(row, dict) and isinstance(row.get('id'), str):
                # Cordis replaces config as a whole, not as a recursive merge.
                rows.setdefault(row['id'], {}).update(row)
    return list(rows.values())


def _model(rows):
    row = next((row for row in rows if row['id'] == 'agent-default-model'), {})
    values = row.get('config')
    if not isinstance(values, dict) or row.get('disabled') is True:
        return None
    provider, model = values.get('provider'), values.get('model')
    if any(not isinstance(value, str) or not MODEL_PATTERN.fullmatch(value)
           for value in (provider, model)):
        return None
    effort = values.get('reasoningEffort')
    return dict(provider=provider, model=model, reasoning_effort=effort if effort in EFFORTS else None)


def _providers(rows, model):
    if not model:
        return []
    provider = model['provider']
    result = []
    for row in rows:
        config = row.get('config')
        if not isinstance(config, dict):
            continue
        if row['id'] == 'llm-pi-ai':
            providers = config.get('providers')
            if not isinstance(providers, dict) or provider not in providers:
                continue
            if row.get('disabled') is True:
                raise ValueError('DSH 桌面版所选 provider 的适配器已停用')
            selected = plain_data(providers[provider])
            if not isinstance(selected, dict):
                raise ValueError('DSH 桌面版所选 provider 配置无效')
            result.append({'id': 'llm-pi-ai', 'disabled': False,
                           'config': {'providers': {provider: selected}}})
        elif row.get('name') == _PROVIDER_PLUGIN and config.get('provider') == provider:
            if row.get('disabled') is True:
                continue
            result.append({'insert': [{'id': row['id'], 'name': _PROVIDER_PLUGIN,
                                       'config': plain_data(config)}]})
    return result


def desktop_configuration(home):
    """Capture selection and only its provider definitions from the same file read.

    Global home providers remain inherited by the headless profile. Credentials
    are references resolved by DSH itself; we never read its credential store.
    """
    rows = _desktop_rows(home)
    model = _model(rows)
    return model, _providers(rows, model)


def dump_provider_patch(patch):
    return yaml.safe_dump(plain_data(patch), allow_unicode=True, sort_keys=False) if patch else ''
