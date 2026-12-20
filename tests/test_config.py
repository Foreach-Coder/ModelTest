import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from app import create_app

class ConfigTests(unittest.TestCase):
    def test_initial_configuration_is_created_and_unknown_version_preserved(self):
        with TemporaryDirectory() as root:
            create_app(root,[])
            path=Path(root)/'config.json'
            self.assertTrue(path.exists())
            path.write_text('{"schema_version":9}')
            with self.assertRaises(ValueError): create_app(root,[])
            self.assertEqual(path.read_text(),'{"schema_version":9}')
    def test_blank_key_is_not_implicit_clear(self):
        with TemporaryDirectory() as root:
            service=create_app(root,[]).extensions['connections']
            record=service.create({'name':'a','type':'api','config':{'base_url':'https://test.invalid','protocol':'responses','api_key':'keep'}})
            service.update(record['id'],{'config':{'api_key':''}})
            self.assertEqual(service.resolve(record['id']).config['api_key'],'keep')
