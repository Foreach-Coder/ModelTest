import unittest
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch, Mock
from pathlib import Path
from flask import Blueprint
from app import create_app
from common.modules.registry import ModuleSpec

class ConnectionTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.app=create_app(self.temp.name,[]); self.service=self.app.extensions['connections']
    def test_concurrent_creates_survive_restart(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda i:self.service.create({'name':str(i),'type':'api','config':{'base_url':'https://example.test','protocol':'responses'}}),range(20)))
        self.assertEqual(len(create_app(self.temp.name,[]).extensions['connections'].list()),20)
    def test_invalid_schema_keeps_file(self):
        path=Path(self.temp.name)/'connections.json'; path.write_text('{"schema_version":99,"connections":[]}')
        before=path.read_bytes()
        with self.assertRaises(ValueError): self.service.create({'name':'x','type':'codex'})
        self.assertEqual(path.read_bytes(),before)
    def test_dsh_snapshot_freezes_desktop_selection(self):
        from common.connections import dsh
        with patch.object(dsh,'discover_dsh',return_value=Mock(path='dsh.cmd')), patch.object(dsh,'desktop_configuration',return_value=({'provider':'deepseek-account','model':'first','reasoning_effort':'high'}, [])):
            snapshot=self.service.resolve_local('dsh')
        self.assertEqual(snapshot.config['desktop_model']['model'],'first')
        with patch.object(dsh,'_execute_dsh_completion',return_value=('answer','')) as execute:
            self.service.complete(snapshot,'prompt')
        self.assertEqual(execute.call_args.kwargs['model_selection']['model'],'first')
    def test_dsh_capabilities_do_not_claim_unsupported_options(self):
        with patch('common.connections.dsh.discover_dsh',return_value=Mock(path='dsh.cmd')),patch('common.connections.dsh.desktop_configuration',return_value=(None, [])): snapshot=self.service.resolve_local('dsh')
        self.assertNotIn('ephemeral',self.service.capabilities(snapshot)['execution_options'])
    def test_route_validation(self):
        for path in ['/../escape','/x']:
            bp=Blueprint('example',__name__)
            bp.add_url_rule('/','home',lambda:'ok')
            bp.add_url_rule(path,'first',lambda:'first')
            if path=='/x': bp.add_url_rule('/x','second',lambda:'second')
            with self.assertRaises(ValueError): create_app(self.temp.name,[ModuleSpec('example','Example',bp,'home')])
    def test_http_crud_and_secret_preservation(self):
        client=self.app.test_client()
        response=client.post('/common/connections/api',json={'name':'proxy','type':'api','config':{'base_url':'https://example.test','protocol':'responses','api_key':'private-test'}})
        self.assertEqual(response.status_code,201)
        item=response.json['connection']; self.assertEqual(set(item),{'id','name','type','enabled','config','defaults','has_key'})
        result=client.put('/common/connections/api/'+item['id'],json={'config':{'api_key':'replacement'}})
        self.assertNotIn('replacement',result.get_data(as_text=True))
        self.assertEqual(self.service.resolve(item['id']).config['api_key'],'replacement')
        self.assertEqual(client.get('/common/connections/').status_code,200)
        self.assertEqual(client.delete('/common/connections/api/'+item['id']).status_code,204)
        self.assertEqual(client.get('/common/connections/api/'+item['id']).status_code,404)

    def test_read_initializes_missing_connections_file(self):
        self.service.list()
        self.assertTrue((Path(self.temp.name)/'connections.json').exists())
