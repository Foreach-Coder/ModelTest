import importlib.util
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

class PlatformTests(unittest.TestCase):
    def test_application_exists(self):
        self.assertTrue(Path('app.py').exists(), 'independent application missing')
    def test_registry_and_empty_portal(self):
        from app import create_app
        from common.modules.registry import ModuleSpec
        from flask import Blueprint
        with TemporaryDirectory() as root:
            self.assertEqual(create_app(root, []).test_client().get('/').status_code, 200)
            bp = Blueprint('demo', __name__)
            bp.route('/')(lambda: 'demo')
            spec = ModuleSpec('demo','示例',bp,'<lambda>')
            self.assertEqual(create_app(root,[spec]).test_client().get('/modules/demo/').data,b'demo')
            with self.assertRaises(ValueError): create_app(root,[spec,spec])
            with self.assertRaises(ValueError): create_app(root,[ModuleSpec('demo','x',bp,'missing')])
    def test_config_preserves_corruption_and_atomic_failure(self):
        from common.config.store import ConfigStore
        with TemporaryDirectory() as root:
            store=ConfigStore(root)
            store.write_json('a.json',{'a':1})
            with patch('common.config.store.os.replace',side_effect=OSError('disk')):
                with self.assertRaises(OSError): store.write_json('a.json',{'a':2})
            self.assertEqual(store.read_json('a.json',{}),{'a':1})
            path=Path(root)/'a.json'; path.write_text('{broken')
            with self.assertRaises(ValueError): store.read_json('a.json',{})
            self.assertEqual(path.read_text(),'{broken')
            with self.assertRaises(ValueError): store.write_json('../escape',{})
    def test_secret_snapshot_and_crud(self):
        from app import create_app
        with TemporaryDirectory() as root:
            app=create_app(root,[]); service=app.extensions['connections']
            record=service.create({'name':'代理','type':'api','config':{'base_url':'http://localhost/v1','protocol':'chat_completions','api_key':'test-only'},'defaults':{'model':'test'}})
            self.assertTrue(record['has_key']); self.assertNotIn('api_key',record['config'])
            snap=service.resolve(record['id'])
            service.update(record['id'],{'name':'新名称'})
            self.assertEqual(snap.name,'代理')
            with self.assertRaises(TypeError): snap.config['api_key']='changed'
            self.assertEqual(service.resolve(record['id']).config['api_key'],'test-only')
            self.assertNotIn(b'test-only',app.test_client().get('/common/connections/api').data)
            service.update(record['id'],{'clear_api_key':True})
            self.assertFalse(service.get(record['id'])['has_key'])
            service.delete(record['id'])
            with self.assertRaises(KeyError): service.resolve(record['id'])

if __name__=='__main__': unittest.main()
