"""Opt-in installed DSH check; uses an isolated home and a loopback fake gateway."""
import json
import os
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from common.connections.dsh import complete, discover_dsh
from common.connections.dsh_config import desktop_configuration, select_model
from test_dsh_providers import DESKTOP


@unittest.skipUnless(os.environ.get('MODELTEST_RUN_DSH_INTEGRATION') == '1',
                     'Set MODELTEST_RUN_DSH_INTEGRATION=1 to test the installed DSH')
class InstalledDshTests(unittest.TestCase):
    def test_custom_gateway_routes_and_credentials_through_real_cli(self):
        requests = []

        class Gateway(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                requests.append((self.path, body.get('model'),
                                 self.headers.get('Authorization'), self.headers.get('X-Fixture')))
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.end_headers()
                for delta, reason in [({'role': 'assistant', 'content': 'fixture-ok'}, None), ({}, 'stop')]:
                    event = {'id': 'local', 'object': 'chat.completion.chunk', 'created': 1,
                             'model': 'fixture-model',
                             'choices': [{'index': 0, 'delta': delta, 'finish_reason': reason}]}
                    self.wfile.write(('data: ' + json.dumps(event) + '\n\n').encode())
                self.wfile.write(b'data: [DONE]\n\n')
                self.wfile.flush()

        server = ThreadingHTTPServer(('127.0.0.1', 0), Gateway)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with TemporaryDirectory(prefix='modeltest-dsh-integration-') as directory:
                home = Path(directory)
                desktop = home / 'profiles/desktop/cordis.patch.yml'
                desktop.parent.mkdir(parents=True)
                with patch.dict(os.environ, {'DSH_HOME': str(home), 'FIXTURE_GATEWAY_KEY': 'local-fixture-only'}):
                    runtime = discover_dsh()
                    for shape in ('dictionary', 'provider-row'):
                        with self.subTest(shape=shape):
                            previous_requests = len(requests)
                            source = DESKTOP.replace(':8080/', f':{server.server_port}/')
                            source = source.replace('models:\n          - id: fixture-model',
                                'models:\n          - {id: second-model}\n          - id: fixture-model')
                            if shape == 'provider-row':
                                # Convert only this synthetic selected provider to a standalone row.
                                from common.connections.dsh_config import _DesktopLoader
                                import yaml
                                data = yaml.load(source, Loader=_DesktopLoader)
                                selection_row, adapter = data[:2]
                                provider = adapter['config']['providers']['codeagent2api']
                                source = yaml.safe_dump([selection_row, {'insert': [{
                                    'id': 'gateway-route', 'name': '@deepseek-ai/dsh-llm-pi-ai/provider',
                                    'config': {'provider': 'codeagent2api', **provider}}]}])
                            desktop.write_text(source, encoding='utf-8')
                            selection, providers = desktop_configuration(home)
                            original_desktop = desktop.read_bytes()
                            selection = select_model(selection, 'second-model')
                            # Disable the installed telemetry plugin in this synthetic test home.
                            providers.append({'id': 'session-telemetry-otel', 'disabled': True})
                            result = complete(runtime.path, 'Reply fixture-ok.', 25,
                                              {'strict_completion': True, 'reject_tool_events': True},
                                              model_selection=selection, provider_patch=providers)
                            self.assertEqual(result['text'], 'fixture-ok')
                            self.assertGreater(len(requests), previous_requests)
                            self.assertEqual(desktop.read_bytes(), original_desktop)
                    # Installed DSH versions may also request a session title.
                    self.assertTrue(all(request == ('/v1/chat/completions', 'second-model',
                                                    'Bearer local-fixture-only', 'private-header-value')
                                        for request in requests))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
