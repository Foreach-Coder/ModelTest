"""Stateless local runtime inspection and preference migration."""
from copy import deepcopy
from flask import Blueprint, request, jsonify
from .redaction import _redacted_upstream_text
runtime = Blueprint('runtime', __name__, url_prefix='/common/runtime')

def validate_local(kind, payload):
    if kind not in ('codex','dsh'): raise ValueError('程序类型无效')
    if not isinstance(payload,dict) or set(payload)-{'path'}: raise ValueError('程序参数无效')
    path=payload.get('path','')
    if not isinstance(path,str) or '\x00' in path: raise ValueError('程序路径无效')
    return path.strip()

@runtime.post('/<kind>/status')
def status(kind):
    path=validate_local(kind,request.get_json(silent=True))
    if kind=='codex':
        from .codex import get_codex_status
        result=get_codex_status(path)
    else:
        from .dsh import get_dsh_status
        result=get_dsh_status(path)
        result['credentials_present']=result.pop('signed_in',False)
        result['authenticated']=None
    return jsonify(result)

@runtime.post('/<kind>/models')
def models(kind):
    path=validate_local(kind,request.get_json(silent=True))
    if kind=='codex':
        from .codex import list_codex_models
        return jsonify(models=list_codex_models(path))
    from .dsh import list_dsh_models
    return jsonify(models=list_dsh_models(path))

@runtime.errorhandler(Exception)
def error(exc):
    return jsonify(error=_redacted_upstream_text(str(exc),'')),400 if isinstance(exc,ValueError) else 502

def migrate_preferences(value, connections, *, inherit_empty=False):
    value=deepcopy(value)
    for kind in ('codex','dsh'):
        options=value.get('modes',{}).get(kind) if isinstance(value,dict) and isinstance(value.get('modes',{}),dict) else None
        if not isinstance(options,dict) or 'connection_id' not in options: continue
        if not isinstance(options['connection_id'],str): raise ValueError('旧连接标识无效')
        record=connections.legacy_local(options.pop('connection_id'),kind)
        if record:
            options.setdefault('path',record['config'].get('path',''))
            if kind=='codex':
                for key,item in record['defaults'].items():
                    if item:
                        # Dubias historically treated blank overrides as connection defaults.
                        if inherit_empty and isinstance(options.get(key),str) and not options[key].strip():
                            options[key]=item
                        else: options.setdefault(key,item)
        else: options.setdefault('path','')
    return value
