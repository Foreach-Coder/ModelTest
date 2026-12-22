"""Validated ability preferences and read-only legacy migration."""
import math
import re
from .factories.registry import default_registry

PREF_PATH = "modules/abilities/config.json"
LEGACY_PATH = "modules/candy/config.json"
MODES = ("api", "codex", "dsh")
FIELDS = {
    "connection_id",
    "path",
    "rounds",
    "timeout",
    "model",
    "reasoning_effort",
    "temperature",
    "use_user_config",
}


def validate_options(value, mode):
    if not isinstance(value, dict) or set(value) - FIELDS:
        raise ValueError("测试参数无效")
    allowed = {"rounds", "timeout", "connection_id" if mode=="api" else "path"}
    if mode == "api":
        allowed |= {"model", "reasoning_effort", "temperature"}
    if mode == "codex":
        allowed |= {"model", "reasoning_effort", "use_user_config"}
    if mode == "dsh":
        allowed.add("model")
    if set(value) - allowed:
        raise ValueError("此模式不支持该参数")
    for field, low, high in [("rounds", 1, 50), ("timeout", 30, 1800)]:
        if field in value and (
            type(value[field]) is not int or not low <= value[field] <= high
        ):
            raise ValueError(f"{field} 必须为 {low}–{high} 的整数")
    for field in ("connection_id", "path", "model", "reasoning_effort"):
        if field in value and not isinstance(value[field], str):
            raise ValueError(f"{field} 无效")
    if "model" in value and not value["model"].strip():
        raise ValueError("请选择模型")
    if (
        mode == "codex"
        and "model" in value
        and not re.fullmatch(r"[A-Za-z0-9._/:-]{1,128}", value["model"])
    ):
        raise ValueError("模型标识无效")
    if mode == 'dsh' and 'model' in value:
        from common.connections.dsh_config import MODEL_PATTERN
        if not MODEL_PATTERN.fullmatch(value['model']):
            raise ValueError('DSH 模型标识无效')
    efforts = (
        ("low", "medium", "high", "xhigh")
        if mode == "codex"
        else ("", "none", "minimal", "low", "medium", "high", "xhigh")
    )
    if "reasoning_effort" in value and value["reasoning_effort"] not in efforts:
        raise ValueError("推理强度无效")
    temperature = value.get("temperature")
    if temperature is not None and (
        type(temperature) not in (int, float)
        or not math.isfinite(temperature)
        or not 0 <= temperature <= 2
    ):
        raise ValueError("温度必须为 0–2 的数值")
    if "use_user_config" in value and type(value["use_user_config"]) is not bool:
        raise ValueError("读取用户配置必须为布尔值")
    return dict(value)



def validate_factory_options(value, factory):
    descriptors = {field['name']: field for field in factory.parameters}
    if not isinstance(value, dict) or set(value) - descriptors.keys():
        raise ValueError('出题参数无效')
    normalized = dict(value)
    for name, item in value.items():
        field = descriptors[name]
        if field['type'] == 'integer':
            if item == '' or item is None:
                if field.get('required', True): raise ValueError('出题参数不能为空')
                normalized[name] = None
            elif type(item) is not int or not field.get('min', -math.inf) <= item <= field.get('max', math.inf):
                raise ValueError('出题参数超出范围')
        elif field['type'] == 'select':
            if not isinstance(item, str) or item not in [option['value'] for option in field['options']]:
                raise ValueError('出题选项无效')
        else: raise ValueError('出题参数类型无效')
    return normalized


def validate_preferences(value, registry=None):
    registry = registry or default_registry()
    if not isinstance(value, dict) or set(value) != {'schema_version','selected_factory','factory_options','selected_mode','modes'}:
        raise ValueError('能力测试配置无效')
    if type(value['schema_version']) is not int or value['schema_version'] != 1:
        raise ValueError('能力测试配置版本无效')
    registry.get(value['selected_factory'])
    if not isinstance(value['factory_options'], dict): raise ValueError('出题配置无效')
    if value['selected_mode'] not in MODES or not isinstance(value['modes'], dict) or set(value['modes']) - set(MODES):
        raise ValueError('测试模式配置无效')
    return {**value, 'factory_options': {key: validate_factory_options(options, registry.get(key)) for key, options in value['factory_options'].items()},
            'modes': {mode: validate_options(options, mode) for mode, options in value['modes'].items()}}


def preferences(store, registry=None):
    from common.connections.local import migrate_preferences
    from common.connections.service import ConnectionService
    with store.lock:
        if store.path(PREF_PATH).exists():
            return validate_preferences(store.read_json(PREF_PATH, {}), registry)
        legacy = store.read_json(LEGACY_PATH, {'schema_version':1,'selected_mode':'api','modes':{}})
        if not isinstance(legacy, dict) or set(legacy) != {'schema_version','selected_mode','modes'}:
            raise ValueError('旧糖果配置无效')
        legacy = migrate_preferences(legacy, ConnectionService(store))
        value = validate_preferences({**legacy, 'selected_factory':'candy', 'factory_options':{}}, registry)
        store.write_json(PREF_PATH, value)
        return value
