import math
from urllib.parse import urlsplit
from .bank import Bank, sdk
from .contexts import Contexts
from .sampling import api_config, sample, public_response

MODES = ('manual','api','codex','dsh')
PREF_PATH = 'modules/dubias/config.json'

def output(value):
    if not isinstance(value,dict) or not isinstance(value.get('text'),str) or not value['text'].strip():
        raise ValueError('请提供非空回答')
    count = value.get('expected_count')
    if type(count) is not int or not 1 <= count <= 10000:
        raise ValueError('要求的数字数量必须是 1–10000 的整数')
    if len(value['text']) > 200000:
        raise ValueError('单份回答不能超过 200000 个字符')
    return dict(text=value['text'], expected_count=count)

def parameters(data, mode):
    if not isinstance(data,dict): raise ValueError('参数必须是对象')
    allowed = {'mode','connection_id','path','model','reasoning_effort','concurrency','retries','timeout','stream'}
    if mode=='api': allowed.remove('path')
    else: allowed.remove('connection_id')
    if set(data)-allowed: raise ValueError('未知测试参数')
    values = dict(connection_id='',path='',model='',reasoning_effort='',concurrency=1 if mode=='dsh' else 3,
                  retries=0 if mode=='api' else 1,timeout=600 if mode=='dsh' else 120,stream=False)
    values.update({k:v for k,v in data.items() if k!='mode'})
    for key in ('connection_id','path','model','reasoning_effort'):
        if not isinstance(values[key],str): raise ValueError('连接、模型和推理强度必须为文本')
        values[key] = values[key].strip()
    for key,low,high in (('concurrency',1,3),('retries',0,3)):
        if type(values[key]) is not int or not low <= values[key] <= high: raise ValueError(f'{key} 超出范围')
    if mode=='api' and values['retries'] != 0: raise ValueError('API 不支持重试')
    if type(values['timeout']) not in (int,float) or not math.isfinite(values['timeout']) or not 1<=values['timeout']<=600:
        raise ValueError('超时必须为 1–600 秒')
    if type(values['stream']) is not bool: raise ValueError('响应方式无效')
    if mode=='dsh':
        from common.connections.dsh_config import MODEL_PATTERN
        if values['model'] and not MODEL_PATTERN.fullmatch(values['model']): raise ValueError('DSH 模型标识无效')
        if values['reasoning_effort']: raise ValueError('DSH 使用所选模型的推理设置')
    if mode=='api': values.pop('path')
    else: values.pop('connection_id')
    return values

def validate_preferences(data):
    if not isinstance(data,dict) or set(data)-{'schema_version','selected_mode','modes','source'}: raise ValueError('模块配置无效')
    if type(data.get('schema_version')) is not int or data['schema_version']!=1: raise ValueError('模块配置版本无效')
    if data.get('selected_mode') not in MODES: raise ValueError('测试方式无效')
    modes = data.get('modes',{})
    if not isinstance(modes,dict) or set(modes)-set(MODES[1:]): raise ValueError('模式配置无效')
    for mode, values in modes.items(): parameters(values,mode)
    source = data.get('source','')
    if not isinstance(source,str) or '\x00' in source: raise ValueError('指纹库来源无效')
    if '://' in source:
        parsed=urlsplit(source)
        if parsed.scheme not in ('http','https') or not parsed.netloc or parsed.username or parsed.password: raise ValueError('指纹库地址无效')
    return data

def preferences(store):
    with store.lock:
        defaults = dict(schema_version=1, selected_mode='manual', modes={}, source='')
        if not store.path(PREF_PATH).exists():
            store.write_json(PREF_PATH, defaults)
        from common.connections.local import migrate_preferences
        from common.connections.service import ConnectionService
        return validate_preferences(migrate_preferences(store.read_json(PREF_PATH, defaults), ConnectionService(store), inherit_empty=True))

class Dubias:
    def __init__(self, store, connections):
        self.store, self.connections = store, connections
        self.bank, self.contexts = Bank(store), Contexts()

    def prepare(self,data):
        mode=data.get('mode')
        if mode not in MODES[1:]: raise ValueError('自动测试方式无效')
        options=parameters(data,mode)
        snapshot=(self.connections.resolve(options['connection_id']) if mode=='api' else self.connections.resolve_local(mode,options['path'], **({'model':options['model']} if mode=='dsh' else {})))
        if snapshot.type!=mode: raise ValueError('连接类型不匹配')
        if mode!='dsh':
            for key in ('model','reasoning_effort'):
                options[key]=options[key] or snapshot.defaults.get(key,'')
            if mode=='codex': options['reasoning_effort']=options['reasoning_effort'] or 'low'
            if not options['model']: raise ValueError('请选择或输入模型')
        if mode=='api':
            if not snapshot.config.get('api_key'): raise ValueError('连接缺少 API Key')
            library = sdk()
            try: library.build_request(api_config(snapshot,options),'validate')
            except Exception as error: raise ValueError('API 参数无效，请检查连接、模型和推理强度') from error
        else:
            status=self.connections.inspect(snapshot)
            if not status.get('available'): raise RuntimeError('所选程序不可用')
        detector=self.bank.load()
        challenges=sdk().generate_challenges(3)
        key=self.contexts.create(snapshot,options,challenges)
        return dict(context_id=key,challenges=challenges,bank_built_at=detector.built_at,
                    connection=dict(id=snapshot.id,name=snapshot.name,type=snapshot.type))

    def probe(self,data):
        if set(data)-{'context_id','challenge_id'}: raise ValueError('采样参数无效')
        with self.contexts.use(data.get('context_id')) as context:
            challenge=context['challenges'].get(str(data.get('challenge_id')))
            if challenge is None: raise ValueError('挑战不存在')
            result = sample(self.connections, context, challenge)
            with self.contexts.lock:
                context['samples'][str(challenge['id'])] = dict(result)
            return public_response(result, context['snapshot'].config.get('api_key', ''))

    def analyze(self,data):
        values=data.get('outputs')
        if not isinstance(values,list) or not 1<=len(values)<=3: raise ValueError('请提供一至三份回答')
        if data.get('context_id') is not None:
            with self.contexts.use(data['context_id']) as context:
                outputs = []
                seen = set()
                with self.contexts.lock:
                    for value in values:
                        if not isinstance(value, dict) or set(value) != {'challenge_id'}:
                            raise ValueError('自动评分只接受挑战标识')
                        key = value['challenge_id']
                        if not isinstance(key, str) or key in seen:
                            raise ValueError('挑战标识无效或重复')
                        challenge = context['challenges'].get(key)
                        saved = context['samples'].get(key)
                        if challenge is None or not saved or not saved['accepted']:
                            raise ValueError('挑战没有有效回答')
                        outputs.append(output(dict(text=saved['text'], expected_count=challenge['expected_count'])))
                        seen.add(key)
                result = self._score(outputs)
                return public_response(result, context['snapshot'].config.get('api_key', ''))
        return self._score([output(value) for value in values])

    def _score(self,outputs):
        detector=self.bank.load()
        try: result=detector.analyze(outputs,strict=False)
        except Exception as error: raise RuntimeError('Dubias 评分失败，请检查回答和指纹库是否有效') from error
        return dict(analysis=result,bank_built_at=detector.built_at)
