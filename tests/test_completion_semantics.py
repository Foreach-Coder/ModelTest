import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
from common.config.store import ConfigStore
from common.connections.service import ConnectionService
from common.connections.errors import StructuredCompletionError

class CompletionSemanticsTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.service=ConnectionService(ConfigStore(self.temp.name))
    def snapshot(self,protocol):
        row=self.service.create({'name':'x','type':'api','config':{'base_url':'https://test.invalid','protocol':protocol},'defaults':{'model':'m'}})
        return self.service.resolve(row['id'])
    def test_truncated_chat_preserves_partial_text_usage(self):
        payload={'choices':[{'message':{'content':'partial'},'finish_reason':'length'}],'usage':{'prompt_tokens':12,'completion_tokens':9}}
        with patch('common.connections.api.request_json',return_value=payload):
            with self.assertRaises(StructuredCompletionError) as error: self.service.complete(self.snapshot('chat_completions'),'p')
        self.assertEqual(error.exception.details.text,'partial')
        self.assertEqual(error.exception.details.usage['input_tokens'],12)
    def test_messages_usage_includes_cache_creation_and_reads(self):
        payload={'content':[{'type':'text','text':'answer'}],'usage':{'input_tokens':10,'cache_creation_input_tokens':20,'cache_read_input_tokens':30,'output_tokens':4}}
        with patch('common.connections.api.request_json',return_value=payload): result=self.service.complete(self.snapshot('messages'),'p')
        self.assertEqual(result['usage']['input_tokens'],60)

    def test_terminal_failures_preserve_responses_and_gemini_partial(self):
        samples=[('responses',{'status':'incomplete','output_text':'partial','usage':{'input_tokens':7,'output_tokens':2}}),('gemini',{'candidates':[{'finishReason':'MAX_TOKENS','content':{'parts':[{'text':'partial'}]}}],'usageMetadata':{'promptTokenCount':7,'candidatesTokenCount':2}})]
        for protocol,payload in samples:
            with patch('common.connections.api.request_json',return_value=payload):
                with self.assertRaises(StructuredCompletionError) as error: self.service.complete(self.snapshot(protocol),'p')
            self.assertEqual(error.exception.details.text,'partial'); self.assertEqual(error.exception.details.usage['input_tokens'],7)
