"""Desktop provider configuration must travel with isolated DSH requests."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import yaml

from app import create_app
from common.connections import dsh


DESKTOP = '''
- id: agent-default-model
  config:
    provider: codeagent2api
    model: fixture-model
    reasoningEffort: off
- id: llm-pi-ai
  config:
    providers:
      codeagent2api:
        api: openai-completions
        baseURL: http://127.0.0.1:8080/v1
        apiKeyEnv: FIXTURE_GATEWAY_KEY
        headers: {X-Fixture: private-header-value}
        compat: {supportsStore: false}
        retryPolicy: {mode: normal, maxRetries: 0}
        models:
          - id: fixture-model
            reasoningEfforts: {off: null, high: high}
      unrelated: {baseURL: 'https://unused.example'}
- id: desktop-only
  config: {expression: !!js 'doNotExecute()'}
- insert:
    - id: unrelated-plugin
      name: example-mcp-plugin
      config: {secret: unrelated-secret}
'''


class DesktopProviderTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.home = root / 'dsh'
        self.desktop = self.home / 'profiles/desktop/cordis.patch.yml'
        self.desktop.parent.mkdir(parents=True)
        self.desktop.write_text(DESKTOP, encoding='utf-8')
        self.enterContext(patch.dict(os.environ, {'DSH_HOME': str(self.home)}))
        self.enterContext(patch('common.connections.dsh.discover_dsh', return_value=
                               dsh.DshRuntime('C:/fixture/dsh.cmd', 'desktop', '1.0.0')))
        self.app = create_app(root / 'modeltest')
        self.client = self.app.test_client()
        self.connections = self.app.extensions['connections']
        self.patches = []
        self.paths = []
        self.answer = ', '.join(str(i) for i in range(100))

    def start_process(self, args, **kwargs):
        path = Path(args[args.index('--patch') + 1])
        self.paths.append(path)
        self.patches.append(yaml.safe_load(path.read_text(encoding='utf-8')))
        events = [
            {'type': 'final', 'text': self.answer},
            {'type': 'status', 'phase': 'turn_end', 'reason': {'kind': 'completed'}},
        ]
        return Mock(returncode=0, communicate=Mock(return_value=(
            '\n'.join(json.dumps(event) for event in events), '')))

    def assert_provider(self, rows):
        adapter = next((row for row in rows if row.get('id') == 'llm-pi-ai'), None)
        self.assertIsNotNone(adapter, 'headless patch lost the desktop provider definition')
        providers = adapter['config']['providers']
        self.assertEqual(set(providers), {'codeagent2api'})
        provider = providers['codeagent2api']
        self.assertEqual(provider['baseURL'], 'http://127.0.0.1:8080/v1')
        self.assertEqual(provider['apiKeyEnv'], 'FIXTURE_GATEWAY_KEY')
        self.assertEqual(provider['headers']['X-Fixture'], 'private-header-value')
        self.assertEqual(provider['models'][0]['reasoningEfforts'], {'off': None, 'high': 'high'})
        self.assertIs(provider['compat']['supportsStore'], False)
        self.assertEqual(provider['retryPolicy'], {'mode': 'normal', 'maxRetries': 0})
        self.assertNotIn('unrelated-secret', str(rows))
        self.assertNotIn('doNotExecute', str(rows))
        self.assertTrue(next(row for row in rows if row.get('id') == 'tool-pwsh')['disabled'])

    def test_shared_transport_keeps_provider_and_removes_temporary_patch(self):
        snapshot = self.connections.resolve_local('dsh')
        with patch('common.connections.dsh.subprocess.Popen', side_effect=self.start_process):
            self.connections.complete(snapshot, 'fixture', options={})
        self.assert_provider(self.patches[0])
        self.assertTrue(all(not path.exists() for path in self.paths))
        self.assertEqual(snapshot.config['desktop_model']['reasoning_effort'], 'off')

    def test_both_modules_use_frozen_provider_without_returning_private_config(self):
        with patch('modules.dubias.bank.Bank.load', return_value=Mock(built_at='fixture')), \
             patch('lmfpd.generate_challenges', return_value=[{'id': '1', 'prompt': 'numbers', 'expected_count': 100}]), \
             patch('common.connections.dsh.subprocess.Popen', side_effect=self.start_process):
            for factory in ('dubias', 'candy', 'countdown'):
                self.desktop.write_text(DESKTOP, encoding='utf-8')
                module = 'dubias' if factory == 'dubias' else 'abilities'
                body = {'mode': 'dsh'}
                probe = {}
                if module == 'abilities':
                    question = self.client.post('/modules/abilities/api/questions', json={
                        'factory_id': factory, 'params': {}}).json
                    body['question_id'] = probe['question_id'] = question['question_id']
                    probe['round'] = 1
                else:
                    probe['challenge_id'] = '1'
                response = self.client.post(f'/modules/{module}/api/contexts', json=body)
                self.assertEqual(response.status_code, 200, response.json)
                self.assertNotIn('private-header-value', response.get_data(as_text=True))
                self.assertNotIn('FIXTURE_GATEWAY_KEY', response.get_data(as_text=True))
                self.desktop.write_text(DESKTOP.replace(':8080/', ':9999/'), encoding='utf-8')
                probe['context_id'] = response.json['context_id']
                result = self.client.post(f'/modules/{module}/api/probe', json=probe)
                self.assertEqual(result.status_code, 200, result.json)
                self.assert_provider(self.patches[-1])
                self.assertNotIn('private-header-value', result.get_data(as_text=True))

    def test_flow_yaml_selection_and_public_status(self):
        self.desktop.write_text('''
- id: agent-default-model
  config: {provider: codeagent2api, model: fixture-model, reasoningEffort: off}
''', encoding='utf-8')
        status = dsh.get_dsh_status()
        self.assertEqual(status['model'], {'provider': 'codeagent2api', 'model': 'fixture-model', 'reasoning_effort': 'off'})

    def test_selected_expression_is_rejected_without_exposing_its_value(self):
        self.desktop.write_text(DESKTOP.replace('baseURL: http://127.0.0.1:8080/v1',
                               "baseURL: !!js 'private-secret-expression'"), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'provider') as caught:
            self.connections.resolve_local('dsh')
        self.assertNotIn('private-secret-expression', str(caught.exception))

    def test_invalid_yaml_does_not_disclose_source_in_error(self):
        self.desktop.write_text('- config: [private-secret', encoding='utf-8')
        with self.assertRaises(ValueError) as caught:
            self.connections.resolve_local('dsh')
        self.assertNotIn('private-secret', str(caught.exception))

    def test_provider_rows_are_carried_without_unrelated_insertions(self):
        self.desktop.write_text('''
- id: agent-default-model
  config: {provider: codeagent2api, model: fixture-model}
- insert:
    - id: gateway-route
      name: '@deepseek-ai/dsh-llm-pi-ai/provider'
      config: {provider: codeagent2api, baseURL: 'http://127.0.0.1:8080/v1', api: openai-completions}
    - id: private-mcp
      name: unrelated-mcp
- id: gateway-route
  config: {provider: codeagent2api, baseURL: 'http://127.0.0.1:8081/v1', api: openai-completions}
''', encoding='utf-8')
        snapshot = self.connections.resolve_local('dsh')
        with patch('common.connections.dsh.subprocess.Popen', side_effect=self.start_process):
            self.connections.complete(snapshot, 'fixture', options={})
        inserted = [row for operation in self.patches[0] for row in operation.get('insert', [])]
        self.assertEqual(len(inserted), 1)
        self.assertEqual(inserted[0]['config']['baseURL'], 'http://127.0.0.1:8081/v1')
        self.assertEqual(inserted[0]['id'], 'gateway-route')

    def test_disabled_adapter_and_recursive_provider_are_rejected(self):
        for content in (
            DESKTOP.replace('- id: llm-pi-ai', '- id: llm-pi-ai\n  disabled: true'),
            DESKTOP.replace('headers: {X-Fixture: private-header-value}', 'headers: &cycle {X-Fixture: *cycle}'),
        ):
            with self.subTest(content=content[:40]):
                self.desktop.write_text(content, encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'provider'):
                    self.connections.resolve_local('dsh')

    def test_builtin_provider_does_not_need_a_custom_patch(self):
        self.desktop.write_text('''
- id: agent-default-model
  config: {provider: deepseek-account, model: deepseek-flash, reasoningEffort: high}
''', encoding='utf-8')
        snapshot = self.connections.resolve_local('dsh')
        self.assertEqual(snapshot.config['desktop_provider_patch'], ())
        with patch('common.connections.dsh.subprocess.Popen', side_effect=self.start_process):
            self.connections.complete(snapshot, 'fixture', options={})
        self.assertTrue(any(row.get('id') == 'deepseek-account' and row['disabled'] is False
                            for row in self.patches[0]))

    def test_model_catalog_only_returns_current_provider_models_and_public_fields(self):
        content = DESKTOP.replace('models:\n          - id: fixture-model',
                                  'models:\n          - {id: second-model, name: Second}\n          - id: fixture-model')
        self.desktop.write_text(content, encoding='utf-8')
        response = self.client.post('/common/runtime/dsh/models', json={'path': ''})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json['models'], [
            {'id': 'second-model', 'label': 'Second', 'is_default': False},
            {'id': 'fixture-model', 'label': 'fixture-model', 'is_default': True},
        ])
        self.assertNotIn('private-header-value', response.get_data(as_text=True))
        self.assertNotIn('FIXTURE_GATEWAY_KEY', response.get_data(as_text=True))

    def test_model_override_reaches_both_modules_without_changing_desktop(self):
        before = self.desktop.read_bytes()
        with patch('modules.dubias.bank.Bank.load', return_value=Mock(built_at='fixture')), \
             patch('lmfpd.generate_challenges', return_value=[{'id': '1', 'prompt': 'numbers', 'expected_count': 100}]), \
             patch('common.connections.dsh.subprocess.Popen', side_effect=self.start_process):
            for factory in ('dubias', 'candy', 'countdown'):
                module = 'dubias' if factory == 'dubias' else 'abilities'
                body = {'mode': 'dsh', 'model': 'second-model'}
                probe = {}
                if module == 'abilities':
                    question = self.client.post('/modules/abilities/api/questions', json={
                        'factory_id': factory, 'params': {}}).json
                    body['question_id'] = probe['question_id'] = question['question_id']
                    probe['round'] = 1
                else:
                    probe['challenge_id'] = '1'
                response = self.client.post(f'/modules/{module}/api/contexts', json=body)
                self.assertEqual(response.status_code, 200, response.json)
                if module == 'abilities':
                    self.assertEqual(response.json['summary']['model']['model'], 'second-model')
                probe['context_id'] = response.json['context_id']
                result = self.client.post(f'/modules/{module}/api/probe', json=probe)
                self.assertEqual(result.status_code, 200, result.json)
                row = next(row for row in self.patches[-1] if row.get('id') == 'agent-default-model')
                self.assertEqual(row['config'], {'provider': 'codeagent2api', 'model': 'second-model'})
                self.assert_provider(self.patches[-1])
        self.assertEqual(self.desktop.read_bytes(), before)

    def test_common_completion_accepts_model_override_and_rejects_invalid_ids(self):
        snapshot = self.connections.resolve_local('dsh')
        with patch('common.connections.dsh.subprocess.Popen', side_effect=self.start_process):
            self.connections.complete(snapshot, 'fixture', model='second-model', options={})
        row = next(row for row in self.patches[-1] if row.get('id') == 'agent-default-model')
        self.assertEqual(row['config']['model'], 'second-model')
        with patch('common.connections.dsh.subprocess.Popen') as start:
            for value in ('bad\nmodel', 'x' * 129, 123):
                with self.assertRaises(ValueError):
                    self.connections.complete(snapshot, 'fixture', model=value, options={})
            start.assert_not_called()

    def test_native_provider_catalog_uses_its_config_and_preserves_current_fallback(self):
        self.desktop.write_text('''
- id: agent-default-model
  config: {provider: deepseek-official, model: current-model}
- id: llm-deepseek
  config:
    models: [{id: configured-model, name: Configured}]
    apiKeyEnv: PRIVATE_REFERENCE
''', encoding='utf-8')
        response = self.client.post('/common/runtime/dsh/models', json={'path': ''})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual([item['id'] for item in response.json['models']], ['configured-model', 'current-model'])
        self.assertTrue(response.json['models'][-1]['is_default'])
        self.assertNotIn('PRIVATE_REFERENCE', response.get_data(as_text=True))
        snapshot = self.connections.resolve_local('dsh', model='configured-model')
        with patch('common.connections.dsh.subprocess.Popen', side_effect=self.start_process):
            self.connections.complete(snapshot, 'fixture', options={})
        adapter = next((row for row in self.patches[-1] if row.get('id') == 'llm-deepseek'), None)
        self.assertIsNotNone(adapter, 'the selected native model also needs its adapter configuration')
        self.assertEqual(adapter['config']['models'][0]['id'], 'configured-model')

    def test_model_override_requires_current_provider_and_preserves_same_model_effort(self):
        from common.connections.dsh_config import select_model
        current = {'provider': 'gateway', 'model': 'first', 'reasoning_effort': 'high'}
        self.assertEqual(select_model(current, 'first'), current)
        self.assertEqual(select_model(current, 'second')['reasoning_effort'], None)
        with self.assertRaisesRegex(ValueError, '桌面版'):
            select_model(None, 'first')


if __name__ == '__main__':
    unittest.main()
