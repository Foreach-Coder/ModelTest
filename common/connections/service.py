from dataclasses import dataclass
from types import MappingProxyType
from copy import deepcopy
from uuid import uuid4
from urllib.parse import urlsplit
import math
import time
from .store import ConnectionStore

@dataclass(frozen=True)
class ConnectionSnapshot:
    id: str
    name: str
    type: str
    config: object
    defaults: object

def freeze(value):
    if isinstance(value,dict): return MappingProxyType({k:freeze(v) for k,v in value.items()})
    if isinstance(value,list): return tuple(freeze(v) for v in value)
    return value

def validate(record):
    if not isinstance(record,dict): raise ValueError('连接必须为对象')
    if set(record)-{'id','name','type','enabled','config','defaults'}: raise ValueError('未知连接字段')
    if not isinstance(record.get('id'),str) or not record['id']: raise ValueError('连接 ID 无效')
    if not isinstance(record.get('name'),str) or not record['name'].strip(): raise ValueError('请填写连接名称')
    if type(record.get('enabled')) is not bool: raise ValueError('启用状态必须为布尔值')
    kind=record.get('type'); config=record.get('config'); defaults=record.get('defaults')
    if kind not in ('api','codex','dsh'): raise ValueError('连接类型无效')
    if not isinstance(config,dict) or not isinstance(defaults,dict): raise ValueError('连接配置必须为对象')
    if set(defaults)-{'model','reasoning_effort'} or any(not isinstance(v,str) for v in defaults.values()): raise ValueError('默认参数无效')
    if kind=='api':
        if set(config)-{'base_url','protocol','api_key'} or any(not isinstance(v,str) for v in config.values()): raise ValueError('API 配置无效')
        url=urlsplit(config.get('base_url',''))
        if url.scheme not in ('http','https') or not url.netloc or url.username or url.password or url.query or url.fragment: raise ValueError('Base URL 无效')
        if config.get('protocol') not in ('responses','chat_completions','messages','gemini'): raise ValueError('API 协议无效')
    elif set(config)-{'path'} or not isinstance(config.get('path',''),str): raise ValueError('程序路径无效')
    if kind=='dsh' and any(defaults.values()): raise ValueError('DSH 不支持默认模型和推理强度覆盖')
    return record

def public(record):
    result=deepcopy(record); result['has_key']=bool(result['config'].pop('api_key',''))
    return result

class ConnectionService:
    def __init__(self,config_store): self.store=ConnectionStore(config_store)
    def _read(self):
        data=self.store.read(); ids=set()
        for item in data['connections']:
            validate(item)
            if item['id'] in ids: raise ValueError('连接 ID 重复')
            ids.add(item['id'])
        return data
    def list(self):
        with self.store.lock: return [public(r) for r in self._read()['connections'] if r['type']=='api']
    def _find(self,data,connection_id):
        for r in data['connections']:
            if r['id']==connection_id and r['type']=='api': return r
        raise KeyError('连接不存在，请重新选择')
    def get(self,connection_id):
        with self.store.lock: return public(self._find(self._read(),connection_id))
    def create(self,payload):
        if not isinstance(payload,dict): raise ValueError('连接必须为对象')
        if set(payload)-{'name','type','enabled','config','defaults'}: raise ValueError('未知连接字段')
        if payload.get('type')!='api': raise ValueError('连接管理仅支持 API')
        record={'id':uuid4().hex,'enabled':True,'config':{},'defaults':{},**deepcopy(payload)}
        validate(record)
        with self.store.lock:
            data=self._read(); data['connections'].append(record); self.store.write(data)
        return public(record)
    def update(self,connection_id,payload):
        if not isinstance(payload,dict) or set(payload)-{'name','type','enabled','config','defaults','clear_api_key'}: raise ValueError('未知连接字段')
        if 'clear_api_key' in payload and type(payload['clear_api_key']) is not bool: raise ValueError('清除密钥状态无效')
        with self.store.lock:
            data=self._read(); old=self._find(data,connection_id); record=deepcopy(old)
            if 'type' in payload and payload['type']!=old['type']: raise ValueError('不能更改已有连接类型')
            for key,value in payload.items():
                if key in ('config','defaults'):
                    if not isinstance(value,dict): raise ValueError('配置必须为对象')
                    updates=deepcopy(value)
                    if key=='config' and updates.get('api_key')=='': updates.pop('api_key')
                    record[key].update(updates)
                elif key!='clear_api_key': record[key]=value
            if payload.get('clear_api_key'): record['config'].pop('api_key',None)
            validate(record); old.clear(); old.update(record); self.store.write(data)
            return public(record)
    def delete(self,connection_id):
        with self.store.lock:
            data=self._read(); record=self._find(data,connection_id); data['connections'].remove(record); self.store.write(data)
    def resolve(self,connection_id):
        with self.store.lock:
            r=self._find(self._read(),connection_id)
            if not r['enabled']: raise ValueError('连接已停用')
            config=deepcopy(r['config'])
            return ConnectionSnapshot(r['id'],r['name'],r['type'],freeze(config),freeze(r['defaults']))
    def legacy_local(self, connection_id, kind):
        """Read-only migration access; never a runtime entry point."""
        with self.store.lock:
            for record in self._read()['connections']:
                if record['id']==connection_id and record['type']==kind and kind in ('codex','dsh'):
                    return public(record)
        return None

    def resolve_local(self, kind, path='', *, model=None):
        from .local import validate_local
        path=validate_local(kind, {'path':path})
        if kind=='codex':
            from .codex import discover_codex
            config={'path':discover_codex(path).path}
        else:
            from .dsh import discover_dsh, desktop_configuration, _dsh_home
            from .dsh_config import select_model
            runtime=discover_dsh(path)
            selection, provider_patch=desktop_configuration(_dsh_home())
            config={'path':runtime.path,'desktop_model':select_model(selection,model),'desktop_provider_patch':provider_patch}
        return ConnectionSnapshot('', 'Codex' if kind=='codex' else 'DeepSeek Harness', kind, freeze(config), freeze({}))

    def capabilities(self,snapshot):
        kind=snapshot.type
        return {'list_models':True,'model_override':True,'reasoning_effort':kind=='codex' or (kind=='api' and snapshot.config['protocol'] in ('responses','chat_completions')),'temperature':kind=='api','streaming':False,'execution_options':[] if kind=='api' else ['strict_completion','reject_tool_events','isolated_workspace','disable_tools']+(['ignore_user_config','ephemeral'] if kind=='codex' else [])}
    def inspect(self,snapshot):
        if snapshot.type=='api':
            models=self.list_models(snapshot)
            return {'available':True,'authenticated':True,'model_count':len(models)}
        if snapshot.type=='codex':
            from .codex import get_codex_status
            return get_codex_status(snapshot.config.get('path',''))
        from .dsh import get_dsh_status
        result=get_dsh_status(snapshot.config.get('path',''))
        result['credentials_present']=result.pop('signed_in',False)
        result['authenticated']=None
        return result
    def list_models(self,snapshot):
        if snapshot.type=='dsh':
            from .dsh import list_dsh_models
            return list_dsh_models(snapshot.config.get('path',''))
        if snapshot.type=='codex':
            from .codex import list_codex_models
            return list_codex_models(snapshot.config.get('path',''))
        from .api import list_models
        return list_models(snapshot)
    def complete(self, snapshot, prompt, *, model=None, reasoning_effort=None, timeout=600, temperature=None, options=None, cancel_event=None):
        from .cancellation import check_cancelled
        check_cancelled(cancel_event)
        transport_options = {} if cancel_event is None else {'cancel_event': cancel_event}
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError('提示词不能为空')
        if type(timeout) not in (int, float) or not math.isfinite(timeout) or (not 1 <= timeout <= 1800):
            raise ValueError('超时必须为 1–1800 秒')
        caps = self.capabilities(snapshot)
        options = {} if options is None else options
        if not isinstance(options, dict) or any((k not in caps['execution_options'] or type(v) is not bool for k, v in options.items())):
            raise ValueError('不支持的执行选项')
        if model is not None and (not caps['model_override']):
            raise ValueError('此连接不支持模型覆盖')
        if reasoning_effort not in (None, '') and (not caps['reasoning_effort']):
            raise ValueError('此连接不支持推理强度覆盖')
        if temperature is not None and (not caps['temperature'] or type(temperature) not in (int, float) or (not math.isfinite(temperature)) or (not 0 <= temperature <= 2)):
            raise ValueError('不支持的温度参数')
        model = model if model is not None else snapshot.defaults.get('model', '')
        effort = reasoning_effort if reasoning_effort is not None else snapshot.defaults.get('reasoning_effort', '')
        if snapshot.type != 'dsh' and (not isinstance(model, str) or not model.strip()):
            raise ValueError('请选择模型')
        if not isinstance(effort, str):
            raise ValueError('推理强度无效')
        if effort and (not caps['reasoning_effort']):
            raise ValueError('此连接的单次调用不支持推理强度覆盖')
        started = time.monotonic()
        if snapshot.type == 'api':
            from .api import complete
            result = complete(snapshot, prompt, model=model, reasoning_effort=effort, timeout=timeout, temperature=temperature, **transport_options)
        elif snapshot.type == 'codex':
            from .codex import complete
            result = complete(snapshot.config.get('path', ''), model, effort, prompt, timeout, options, **transport_options)
        else:
            from .dsh import complete
            from .dsh_config import select_model
            selection=select_model(snapshot.config.get('desktop_model'),model)
            result = complete(snapshot.config.get('path', ''), prompt, timeout, options, model_selection=selection, provider_patch=snapshot.config.get('desktop_provider_patch', ()), **transport_options)
        return {**result, 'elapsed_seconds': time.monotonic() - started}
