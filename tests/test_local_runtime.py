import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch, Mock
from app import create_app

class LocalRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.app=create_app(self.temp.name); self.client=self.app.test_client(); self.service=self.app.extensions['connections']
    def test_rejects_new_cli_and_hides_preserved_legacy(self):
        for kind in ('codex','dsh'):
            self.assertEqual(self.client.post('/common/connections/api',json={'name':'x','type':kind}).status_code,400)
        self.service.store.write({'schema_version':1,'connections':[{'id':'old','name':'old','type':'codex','enabled':True,'config':{'path':'old.exe'},'defaults':{}}]})
        self.assertEqual(self.service.list(),[])
        self.assertEqual(self.client.get('/common/connections/api/old').status_code,404)
        self.assertEqual(self.service.legacy_local('old','codex')['config']['path'],'old.exe')
        self.assertEqual(len(self.service.store.read()['connections']),1)
    def test_status_models_do_not_read_connections(self):
        with patch.object(self.service,'_read',side_effect=AssertionError('database access')), patch('common.connections.codex.get_codex_status',return_value={'available':True,'path':'fixture.exe'}),patch('common.connections.codex.list_codex_models',return_value=[{'id':'fixture','label':'Fixture'}]):
            self.assertEqual(self.client.post('/common/runtime/codex/status',json={'path':''}).status_code,200)
            self.assertEqual(self.client.post('/common/runtime/codex/models',json={'path':''}).json,{'models':[{'id':'fixture','label':'Fixture'}]})
        for body in ({'path':3},{'path':'a\u0000b'},{'extra':1}):
            self.assertEqual(self.client.post('/common/runtime/codex/status',json=body).status_code,400)
    def test_local_snapshot_and_both_modules_without_connections(self):
        with patch('common.connections.codex.discover_codex',return_value=Mock(path='C:/fixture/codex.exe')),patch('common.connections.dsh.discover_dsh',return_value=Mock(path='C:/fixture/dsh.cmd')),patch('common.connections.dsh.desktop_configuration',return_value=({'model':'desktop'}, [])),patch.object(self.service,'inspect',return_value={'available':True}),patch('modules.dubias.bank.Bank.load',return_value=Mock(built_at='fixture')):
            for kind in ('codex','dsh'):
                snapshot=self.service.resolve_local(kind)
                self.assertTrue(snapshot.config['path'].startswith('C:/fixture/'))
                if kind=='dsh': self.assertEqual(snapshot.config['desktop_model']['model'],'desktop')
                for module in ('abilities','dubias'):
                    body={'mode':kind,'path':''}
                    if kind=='codex': body['model']='fixture'
                    if module=='abilities': body['question_id']=self.client.post('/modules/abilities/api/questions',json={'factory_id':'candy','params':{}}).json['question_id']
                    response=self.client.post(f'/modules/{module}/api/contexts',json=body)
                    self.assertEqual(response.status_code,200,response.json)
    def test_cli_fields_validate_before_discovery_and_preferences_reject_ids(self):
        with patch('common.connections.codex.discover_codex',side_effect=AssertionError('must validate first')):
            for module in ('abilities','dubias'):
                body={'mode':'codex','path':4,'question_id':self.client.post('/modules/abilities/api/questions',json={'factory_id':'candy','params':{}}).json['question_id']} if module=='abilities' else {'mode':'codex','path':4}
                self.assertEqual(self.client.post(f'/modules/{module}/api/contexts',json=body).status_code,400)
                value={'schema_version':1,'selected_mode':'codex','modes':{'codex':{'connection_id':'legacy'}}}
                self.assertEqual(self.client.put(f'/modules/{module}/api/preferences',json=value).status_code,400)
    def test_migration_preserves_records_keys_and_only_matching_legacy_preferences(self):
        api=self.service.create({'name':'api','type':'api','config':{'base_url':'https://example.test','protocol':'responses','api_key':'fixture-key'}})
        data=self.service.store.read();data['connections'].append({'id':'old','name':'old','type':'codex','enabled':True,'config':{'path':'manual.exe'},'defaults':{'model':'preferred','reasoning_effort':'high'}}); self.service.store.write(data)
        before=self.service.store.read()
        for module in ('abilities','dubias'):
            self.app.extensions['config_store'].write_json(f'modules/{"candy" if module == "abilities" else module}/config.json',{'schema_version':1,'selected_mode':'codex','modes':{'codex':{'connection_id':'old'},'dsh':{'connection_id':'old'}}})
            value=self.client.get(f'/modules/{module}/api/preferences').json
            self.assertEqual(value['modes']['codex'],{'path':'manual.exe','model':'preferred','reasoning_effort':'high'})
            self.assertEqual(value['modes']['dsh'],{'path':''})
        self.assertEqual(self.service.store.read(),before)
        self.assertEqual(self.service.resolve(api['id']).config['api_key'],'fixture-key')
    def test_dubias_corrupt_preferences_cannot_be_overwritten(self):
        store=self.app.extensions['config_store'];path=store.path('modules/dubias/config.json');path.parent.mkdir(parents=True);path.write_text('{bad',encoding='utf8')
        self.assertEqual(self.client.put('/modules/dubias/api/preferences',json={'schema_version':1,'selected_mode':'manual','modes':{}}).status_code,400)
        self.assertEqual(path.read_text(),'{bad')
    def test_malformed_legacy_preference_is_reported_without_rewriting(self):
        store=self.app.extensions['config_store']
        for module in ('abilities','dubias'):
            name=f'modules/{"candy" if module == "abilities" else module}/config.json'
            value={'schema_version':1,'selected_mode':'codex','modes':{'codex':{'connection_id':42}}}
            store.write_json(name,value)
            self.assertEqual(self.client.get(f'/modules/{module}/api/preferences').status_code,400)
            self.assertEqual(store.read_json(name,{}),value)
    def test_legacy_dubias_blank_overrides_inherit_but_explicit_overrides_survive(self):
        self.service.store.write({'schema_version':1,'connections':[{'id':'old','name':'Old','type':'codex','enabled':True,'config':{'path':'manual.exe'},'defaults':{'model':'old-model','reasoning_effort':'high'}}]})
        store=self.app.extensions['config_store']
        for override, expected in [({'model':'','reasoning_effort':''},{'model':'old-model','reasoning_effort':'high'}),({'model':'chosen','reasoning_effort':'low'},{'model':'chosen','reasoning_effort':'low'})]:
            saved={'schema_version':1,'selected_mode':'codex','modes':{'codex':{'connection_id':'old',**override}}}
            store.write_json('modules/dubias/config.json',saved)
            result=self.client.get('/modules/dubias/api/preferences')
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json['modes']['codex'],{'path':'manual.exe',**expected})
            self.assertEqual(store.read_json('modules/dubias/config.json',{}),saved)
        current={'schema_version':1,'selected_mode':'codex','modes':{'codex':{'path':'new.exe','model':'','reasoning_effort':''}}}
        store.write_json('modules/dubias/config.json',current)
        self.assertEqual(self.client.get('/modules/dubias/api/preferences').json,current)
    def test_candy_migration_does_not_apply_dubias_blank_inheritance(self):
        from common.connections.local import migrate_preferences
        self.service.store.write({'schema_version':1,'connections':[{'id':'old','name':'Old','type':'codex','enabled':True,'config':{'path':'manual.exe'},'defaults':{'model':'old-model','reasoning_effort':'high'}}]})
        value={'schema_version':1,'selected_mode':'codex','modes':{'codex':{'connection_id':'old','model':'chosen','reasoning_effort':''}}}
        migrated=migrate_preferences(value,self.service)
        self.assertEqual(migrated['modes']['codex'],{'path':'manual.exe','model':'chosen','reasoning_effort':''})
