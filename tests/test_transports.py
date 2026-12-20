import unittest
import io
import json
from tempfile import TemporaryDirectory
from unittest.mock import patch, Mock
from urllib.error import HTTPError

class TransportTests(unittest.TestCase):
    def setUp(self):
        from common.config.store import ConfigStore
        from common.connections.service import ConnectionService
        self.temp=TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.service=ConnectionService(ConfigStore(self.temp.name))
    def snapshot(self,protocol):
        r=self.service.create({'name':'API','type':'api','config':{'protocol':protocol,'base_url':'https://example.test/v1','api_key':'secret-value'},'defaults':{'model':'m'}})
        return self.service.resolve(r['id'])
    def test_four_protocols(self):
        from common.connections import api
        samples={'chat_completions':{'choices':[{'message':{'content':'hello'}}]},'messages':{'content':[{'type':'text','text':'hello'}]},'responses':{'output':[{'type':'message','content':[{'type':'output_text','text':'hello'}]}]},'gemini':{'candidates':[{'content':{'parts':[{'text':'hello'}]}}]}}
        for protocol,payload in samples.items():
            response=io.BytesIO(json.dumps(payload).encode()); response.status=200; response.headers={'Content-Type':'application/json'}
            with patch.object(api.urllib.request,'urlopen',return_value=response):
                result=self.service.complete(self.snapshot(protocol),'prompt')
            self.assertEqual(result['text'],'hello'); self.assertIsNone(result['usage'])
    def test_http_diagnostic_redacts_secret(self):
        from common.connections import api
        error=HTTPError('https://example.test',403,'forbidden',{'Content-Type':'text/html'},io.BytesIO(b'<p>secret-value</p>'))
        with patch.object(api.urllib.request,'urlopen',side_effect=error):
            with self.assertRaises(RuntimeError) as caught: self.service.complete(self.snapshot('messages'),'prompt')
        self.assertIn('403',str(caught.exception)); self.assertIn('text/html',str(caught.exception)); self.assertNotIn('secret-value',str(caught.exception))
    def test_unsupported_overrides(self):
        snap=self.snapshot('messages')
        with self.assertRaises(ValueError): self.service.complete(snap,'p',reasoning_effort='high')
        with self.assertRaises(ValueError): self.service.complete(snap,'p',options={'arbitrary':True})


class GenericCodexTests(unittest.TestCase):
    def test_normal_uses_output_file_not_agent_event(self):
        from common.connections import codex
        from pathlib import Path
        with patch.object(codex,'discover_codex',return_value=codex.CodexRuntime('codex.exe','test','1')), patch.object(codex,'_check_login'):
            def run(args,prompt,timeout,**kwargs):
                Path(args[args.index('--output-last-message')+1]).write_text('authoritative')
                return ('{"type":"item.completed","item":{"type":"agent_message","text":"event only"}}','',0)
            with patch.object(codex,'_run_codex_process',side_effect=run):
                result=codex.complete('','m','high','p',20,{'ignore_user_config':True,'ephemeral':True})
        self.assertEqual(result['text'],'authoritative')
    def test_strict_options_validate_completion_and_reject_tool_events(self):
        from common.connections import codex
        with patch.object(codex,'discover_codex',return_value=codex.CodexRuntime('codex.exe','test','1')), patch.object(codex,'_check_login'):
            for output in ['{"type":"item.completed","item":{"type":"agent_message","text":"x"}}', '{"type":"item.started","item":{"type":"command_execution"}}\n{"type":"turn.completed"}']:
                with patch.object(codex,'_run_codex_process',return_value=(output,'',0)):
                    with self.assertRaises(codex.CodexExecutionError): codex.complete('','m','','p',20,{'strict_completion':True,'reject_tool_events':True})

class GenericTimeoutTests(unittest.TestCase):
    def test_service_allows_eighteen_hundred_seconds_for_caller(self):
        from common.config.store import ConfigStore
        from common.connections.service import ConnectionService
        with TemporaryDirectory() as root:
            service=ConnectionService(ConfigStore(root))
            with patch('common.connections.codex.discover_codex',return_value=Mock(path='codex.exe')): snapshot=service.resolve_local('codex')
            with patch('common.connections.codex.complete',return_value={'text':'ok','usage':None}) as complete:
                result=service.complete(snapshot,'p',model='m',timeout=1800)
            self.assertEqual(result['text'],'ok')
            self.assertEqual(complete.call_args.args[4],1800)

class ReviewRegressionTests(unittest.TestCase):
    def setUp(self):
        from common.connections.service import ConnectionService
        from common.config.store import ConfigStore
        self.temp=TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.service=ConnectionService(ConfigStore(self.temp.name))
    def snapshot(self,kind='codex',protocol='messages'):
        config={'base_url':'https://test.invalid','protocol':protocol} if kind=='api' else {}
        defaults={'model':'m','reasoning_effort':'high'} if kind!='dsh' else {}
        if kind!='api':
            from common.connections.service import ConnectionSnapshot, freeze
            with patch(f'common.connections.{kind}.discover_{kind}',return_value=Mock(path=kind+'.exe')),patch('common.connections.dsh._desktop_model_selection',return_value=None): snapshot=self.service.resolve_local(kind)
            return ConnectionSnapshot(snapshot.id,snapshot.name,kind,snapshot.config,freeze(defaults))
        r=self.service.create({'name':'test','type':kind,'config':config,'defaults':defaults})
        with patch('common.connections.dsh._desktop_model_selection',return_value=None): return self.service.resolve(r['id'])
    def test_blank_effort_clears_sdk_default_for_messages_and_gemini(self):
        for protocol in ('messages','gemini'):
            with patch('common.connections.api.complete',return_value={'text':'ok','usage':None}) as run:
                result=self.service.complete(self.snapshot('api',protocol),'p',reasoning_effort='')
            self.assertEqual(result['text'],'ok'); self.assertEqual(run.call_args.kwargs['reasoning_effort'],'')
    def test_strict_codex_requires_message_event_even_with_file(self):
        from common.connections import codex
        with patch.object(codex,'discover_codex',return_value=codex.CodexRuntime('x','test','1')),patch.object(codex,'_check_login'):
            def run(*args,**kwargs):
                kwargs['output_path'].write_text('file-only answer')
                return ('{"type":"turn.completed"}','',0)
            with patch.object(codex,'_run_codex_process',side_effect=run):
                with self.assertRaises(codex.CodexExecutionError): self.service.complete(self.snapshot(),'p',options={'strict_completion':True})
    def test_codex_event_failures_retain_partial_details(self):
        from common.connections import codex
        with patch.object(codex,'discover_codex',return_value=codex.CodexRuntime('x','test','1')),patch.object(codex,'_check_login'):
            for end in ('{"type":"turn.failed"}','bad json','{"type":"item.completed","item":{"type":"command_execution"}}'):
                def run(*args,**kwargs):
                    kwargs['output_path'].write_text('partial')
                    return ('{"type":"turn.completed","usage":{"input_tokens":10,"output_tokens":3}}\n'+end,'',0)
                with patch.object(codex,'_run_codex_process',side_effect=run):
                    with self.assertRaises(codex.CodexExecutionError) as error: self.service.complete(self.snapshot(),'p',options={'strict_completion':True,'reject_tool_events':True})
                self.assertEqual(error.exception.details.text,'partial'); self.assertEqual(error.exception.details.usage['input_tokens'],10)
    def test_dsh_rejection_retains_partial_details(self):
        from common.connections import dsh
        with patch.object(dsh,'_execute_dsh_completion',return_value=('partial','{"type":"tool_call"}')):
            with self.assertRaises(dsh.DshExecutionError) as error: self.service.complete(self.snapshot('dsh'),'p',options={'reject_tool_events':True})
        self.assertEqual(error.exception.details.text,'partial')
    def test_dsh_strict_malformed_event_keeps_partial_details(self):
        from common.connections import dsh
        output='bad json\n{"type":"status","phase":"turn_end","reason":{"kind":"completed"}}'
        with patch.object(dsh,'_execute_dsh_completion',return_value=('partial',output)):
            with self.assertRaises(dsh.DshExecutionError) as error: self.service.complete(self.snapshot('dsh'),'p',options={'strict_completion':True})
        self.assertEqual(error.exception.details.text,'partial')
