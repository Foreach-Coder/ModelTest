from dataclasses import dataclass
import re
from flask import Blueprint

@dataclass(frozen=True)
class ModuleSpec:
    id: str
    name: str
    blueprint: Blueprint
    entry_endpoint: str
    order: int | None = None

def register_modules(app, specs):
    seen=set()
    for spec in specs:
        if not isinstance(spec.id,str) or not re.fullmatch('[a-z][a-z0-9]*',spec.id) or spec.id in seen:
            raise ValueError(f'模块 ID 无效或重复：{spec.id}')
        seen.add(spec.id)
        if not isinstance(spec.name,str) or not spec.name.strip() or (spec.order is not None and type(spec.order) is not int):
            raise ValueError(f'模块名称或排序无效：{spec.id}')
        if not isinstance(spec.blueprint,Blueprint) or spec.blueprint.name != spec.id:
            raise ValueError(f'模块 Blueprint 名称不匹配：{spec.id}')
        prefix=f'/modules/{spec.id}'
        try: app.register_blueprint(spec.blueprint,url_prefix=prefix)
        except Exception as exc: raise ValueError(f'模块 {spec.id} 注册失败：{exc}') from exc
        rules=[rule for rule in app.url_map.iter_rules() if rule.endpoint.startswith(spec.id+'.')]
        for rule in rules:
            if not rule.rule.startswith(prefix+'/') or '..' in rule.rule or '//' in rule.rule:
                raise ValueError(f'模块 {spec.id} 路由越界：{rule.rule}')
        entry=[rule for rule in rules if rule.endpoint == spec.id+'.'+spec.entry_endpoint and 'GET' in rule.methods and not (rule.arguments-set(rule.defaults or {}))]
        if not entry: raise ValueError(f'模块 {spec.id} 首页 endpoint 无效')
    combinations=set()
    for rule in app.url_map.iter_rules():
        # Canonicalize variable names so /<id> and /<name> also conflict.
        path=re.sub(r'<(?:(\w+):)?\w+>',lambda m:'<'+(m[1] or 'string')+'>',rule.rule)
        for method in rule.methods-{'OPTIONS'}:
            key=(path,method)
            if key in combinations: raise ValueError(f'路由方法冲突：{rule.endpoint} {method} {path}')
            combinations.add(key)
    return [s for _,s in sorted(enumerate(specs),key=lambda item:(item[1].order if item[1].order is not None else item[0],item[0]))]
