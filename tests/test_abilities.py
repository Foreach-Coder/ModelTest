import tempfile
import unittest
from unittest.mock import patch
from app import create_app

class AbilitiesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.app = create_app(self.temp.name); self.client = self.app.test_client()
        self.connections = self.app.extensions['connections']
        self.connection = self.connections.create({'name':'test','type':'api','config':{'base_url':'https://example.invalid','protocol':'chat_completions','api_key':'private-key'},'defaults':{'model':'test'}})
    def question(self, factory='countdown', params=None):
        response = self.client.post('/modules/abilities/api/questions',json={'factory_id':factory,'params':params or {'source':'fixed'} if factory=='countdown' else params or {}})
        self.assertEqual(response.status_code,200,response.json)
        return response.json
    def batch(self, question):
        response=self.client.post('/modules/abilities/api/contexts',json={'question_id':question['question_id'],'mode':'api','connection_id':self.connection['id'],'rounds':2})
        self.assertEqual(response.status_code,200,response.json)
        return response.json
    def probe(self, batch, number=1, **extra):
        return self.client.post('/modules/abilities/api/probe',json={'context_id':batch['context_id'],'question_id':batch['question']['question_id'],'round':number,**extra})
    def test_preview_batch_release_and_independent_rounds(self):
        question=self.question(); batch=self.batch(question)
        self.assertEqual(batch['question'], question)
        self.client.delete('/modules/abilities/api/questions/'+question['question_id'])
        self.assertEqual(self.client.post('/modules/abilities/api/contexts',json={'question_id':question['question_id']}).status_code,410)
        seen=[]
        def complete(snapshot,prompt,**options):
            seen.append((snapshot,prompt,options)); return {'text':'<final-answer>(100+3)*(6*75/50)+25</final-answer>','usage':{'output_tokens':3}}
        with patch.object(self.connections,'complete',side_effect=complete):
            for i in (1,2):
                result=self.probe(batch,i).json
                self.assertEqual(result['execution_status'],'completed'); self.assertEqual(result['grading_status'],'correct')
            self.assertEqual(self.probe(batch,2).status_code,400)
        self.assertEqual(len(seen),2); self.assertEqual(seen[0],seen[1]); self.assertEqual(seen[0][1],question['prompt'])
    def test_expired_mismatched_and_invalid_requests_never_call(self):
        q=self.question(); batch=self.batch(q)
        with patch.object(self.connections,'complete') as call:
            self.assertEqual(self.probe(batch,question_id='other').status_code,409)
            self.assertEqual(self.probe(batch,0).status_code,400)
            self.app.extensions['abilities'].contexts.items[batch['context_id']]['touched']-=2200
            self.assertEqual(self.probe(batch).status_code,410)
            call.assert_not_called()
    def test_third_factory_grading_error_and_recursive_redaction(self):
        from modules.abilities.service import Abilities
        from modules.abilities.factories.registry import FactoryRegistry
        from modules.abilities.contracts import GradeResult
        from dataclasses import dataclass
        @dataclass(frozen=True)
        class Question:
            question_id: str='custom-private-key-instance'
            prompt: str='custom prompt'
            def public(self): return {'question_id':self.question_id,'factory_id':'custom','version':'1','title':'Custom','prompt':self.prompt,'parameters':{}}
            def grade(self, answer):
                if answer=='explode': raise RuntimeError('grading private-key')
                return GradeResult('correct',{'nested':['private-key']},'private-key')
        class Factory:
            id='custom'; parameters=[]
            def create(self,params): return Question()
        service=Abilities(self.app.extensions['config_store'],self.connections,FactoryRegistry([Factory()]))
        self.app.extensions['abilities']=service
        service.store.write_json('modules/abilities/config.json', {'schema_version':1,'selected_factory':'custom','factory_options':{},'selected_mode':'api','modes':{}})
        q=self.question('custom'); batch=self.batch(q)
        with patch.object(self.connections,'complete',return_value={'text':'private-key','usage':{'output_tokens':5}}):
            result=self.probe(batch).json
        self.assertEqual(result['grading_status'],'correct'); self.assertEqual(result['question_id'], 'custom-private-key-instance'); self.assertNotIn('private-key',str({k:v for k,v in result.items() if k != 'question_id'})); self.assertEqual(result['final_answer'],{'nested':['[REDACTED]']})
        with patch.object(self.connections,'complete',return_value={'text':'explode','usage':{'output_tokens':5}}):
            result=self.probe(batch,2).json
        self.assertEqual(result['status'],'grading_error'); self.assertEqual(result['execution_status'],'completed'); self.assertEqual(result['usage']['output_tokens'],5); self.assertNotIn('private-key',str({k:v for k,v in result.items() if k != 'question_id'}))
    def test_migration_and_corruption_protection(self):
        store=self.app.extensions['config_store']; old={'schema_version':1,'selected_mode':'api','modes':{'api':{'rounds':2}}}
        store.write_json('modules/candy/config.json',old)
        response=self.client.get('/modules/abilities/api/preferences')
        self.assertEqual(response.status_code,200); self.assertEqual(response.json['selected_factory'],'candy'); self.assertEqual(response.json['modes'],old['modes'])
        self.assertEqual(store.read_json('modules/candy/config.json',{}),old)
        path=store.path('modules/abilities/config.json'); path.write_text('{broken',encoding='utf8')
        self.assertEqual(self.client.get('/modules/abilities/api/preferences').status_code,400)
        self.assertEqual(self.client.put('/modules/abilities/api/preferences',json=response.json).status_code,400)
        self.assertEqual(path.read_text(),'{broken')
    def test_preferences_do_not_create_questions_or_consume_seeds(self):
        from modules.abilities.factories.countdown import CountdownFactory
        prefs={'schema_version':1,'selected_factory':'countdown','factory_options':{'countdown':{'source':'generated','seed':None}},'selected_mode':'api','modes':{}}
        with patch.object(CountdownFactory,'create',side_effect=AssertionError('must not create')):
            self.assertEqual(self.client.put('/modules/abilities/api/preferences',json=prefs).status_code,200)
            self.assertEqual(self.client.get('/modules/abilities/api/preferences').json,prefs)
            prefs['factory_options']['countdown']['seed']=True
            self.assertEqual(self.client.put('/modules/abilities/api/preferences',json=prefs).status_code,400)
    def test_preview_capacity_expiry_and_legacy_redirect(self):
        q=self.question(); service=self.app.extensions['abilities']
        for i in range(128): self.question('candy')
        self.assertEqual(len(service.questions.items),128)
        self.assertEqual(self.client.post('/modules/abilities/api/contexts',json={'question_id':q['question_id']}).status_code,410)
        q=self.question(); service.questions.items[q['question_id']]['touched']-=2200
        self.assertEqual(self.client.post('/modules/abilities/api/contexts',json={'question_id':q['question_id']}).status_code,410)
        self.assertEqual(self.client.get('/modules/candy/').status_code,302)
    def test_timeout_preserves_partial_usage_without_grading(self):
        batch=self.batch(self.question())
        with patch.object(self.connections,'complete',side_effect=TimeoutError('private-key')):
            result=self.probe(batch).json
        self.assertEqual(result['execution_status'],'timeout'); self.assertIsNone(result['grading_status']); self.assertIsNone(result['tps']); self.assertNotIn('private-key',str(result))

    def test_generated_seed_normalization_and_fixed_seed_retention(self):
        prefs={'schema_version':1,'selected_factory':'countdown','factory_options':{'countdown':{'source':'fixed','seed':42}},'selected_mode':'api','modes':{}}
        saved=self.client.put('/modules/abilities/api/preferences',json=prefs)
        self.assertEqual(saved.json,prefs)
        fixed=self.question(params=prefs['factory_options']['countdown'])
        self.assertEqual(fixed['parameters'],{'source':'fixed'})
        first=self.question(params={'source':'generated','seed':42})
        second=self.question(params={'source':'generated','seed':42})
        self.assertEqual(first['prompt'],second['prompt']); self.assertNotEqual(first['question_id'],second['question_id'])
        generated=self.question(params={'source':'generated','seed':''})
        self.assertIs(type(generated['parameters']['seed']),int)
    def test_wrapped_timeout_keeps_partial_output_and_grading_is_not_called(self):
        from common.connections.errors import StructuredCompletionError, CompletionFailureDetails
        import subprocess
        batch=self.batch(self.question())
        error=StructuredCompletionError('timeout private-key',details=CompletionFailureDetails(text='partial private-key',usage={'output_tokens':4}))
        error.__cause__=subprocess.TimeoutExpired('fixture',30)
        with patch.object(self.connections,'complete',side_effect=error):
            result=self.probe(batch).json
        self.assertEqual(result['execution_status'],'timeout'); self.assertIsNone(result['grading_status'])
        self.assertEqual(result['answer'],'partial [REDACTED]'); self.assertEqual(result['usage'],{'output_tokens':4}); self.assertIsNone(result['tps'])
    def test_factory_error_and_mutual_exclusion_do_not_request_model(self):
        from modules.abilities.factories.countdown import CountdownFactory
        with patch.object(self.connections,'complete') as complete:
            with patch.object(CountdownFactory,'create',side_effect=RuntimeError('出题不可用')):
                response=self.client.post('/modules/abilities/api/questions',json={'factory_id':'countdown','params':{}})
                self.assertEqual(response.status_code,503); self.assertEqual(response.json,{'error':'出题不可用'})
            batch=self.batch(self.question())
            with self.app.extensions['abilities'].contexts.use(batch['context_id']):
                self.assertEqual(self.probe(batch).status_code,400)
            complete.assert_not_called()

    def test_short_secret_cannot_rewrite_protocol_fields(self):
        for secret in ('correct','status','completed','question_id'):
            self.connections.update(self.connection['id'], {'config':{'api_key':secret}})
            batch=self.batch(self.question('candy'))
            with patch.object(self.connections,'complete',return_value={'text':'<final-answer>21</final-answer>','usage':{'output_tokens':2}}):
                result=self.probe(batch).json
            self.assertEqual(result['status'],'correct')
            self.assertEqual(result['grading_status'],'correct')
            self.assertEqual(result['execution_status'],'completed')
            self.assertEqual(result['question_id'],batch['question']['question_id'])
    def test_invalid_grading_reason_is_grading_error(self):
        from modules.abilities.contracts import GradeResult
        from modules.abilities.factories.candy import CandyQuestion
        batch=self.batch(self.question('candy'))
        with patch.object(self.connections,'complete',return_value={'text':'answer','usage':{'output_tokens':2}}), patch.object(CandyQuestion,'grade',return_value=GradeResult('correct',21,object())):
            response=self.probe(batch)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json['status'],'grading_error')
        self.assertEqual(response.json['execution_status'],'completed')
        self.assertEqual(response.json['answer'],'answer')

    def test_structured_grading_result_normalizes_json_keys(self):
        from modules.abilities.contracts import GradeResult
        from modules.abilities.factories.candy import CandyQuestion
        cases = [
            ({1: 'one', 'label': 'value'}, {'1': 'one', 'label': 'value'}),
            ({'nested': [{1: 'one', 'label': 'value'}]}, {'nested': [{'1': 'one', 'label': 'value'}]}),
        ]
        for final_answer, expected in cases:
            with self.subTest(final_answer=final_answer):
                batch = self.batch(self.question('candy'))
                with patch.object(self.connections, 'complete', return_value={'text': 'full answer', 'usage': {'output_tokens': 2}}) as complete, patch.object(CandyQuestion, 'grade', return_value=GradeResult('correct', final_answer, None)):
                    response = self.probe(batch)
                self.assertEqual(response.status_code, 200)
                result = response.json
                self.assertEqual(result['status'], 'correct')
                self.assertEqual(result['grading_status'], 'correct')
                self.assertEqual(result['execution_status'], 'completed')
                self.assertEqual(result['final_answer'], expected)
                self.assertEqual(result['answer'], 'full answer')
                self.assertEqual(result['usage'], {'output_tokens': 2})
                self.assertIsNotNone(result['tps'])
                self.assertIsNone(result['error'])
                self.assertEqual(complete.call_count, 1)

    def test_unserializable_grading_result_preserves_completed_execution(self):
        from modules.abilities.contracts import GradeResult
        from modules.abilities.factories.candy import CandyQuestion
        for final_answer in ({'value': object()}, {'nested': [float('inf')]}, float('nan')):
            with self.subTest(final_answer=final_answer):
                batch = self.batch(self.question('candy'))
                with patch.object(self.connections, 'complete', return_value={'text': 'full answer', 'usage': {'output_tokens': 2}}) as complete, patch.object(CandyQuestion, 'grade', return_value=GradeResult('correct', final_answer, None)):
                    response = self.probe(batch)
                self.assertEqual(response.status_code, 200)
                result = response.json
                self.assertEqual(result['status'], 'grading_error')
                self.assertEqual(result['execution_status'], 'completed')
                self.assertEqual(result['grading_status'], 'error')
                self.assertEqual(result['answer'], 'full answer')
                self.assertEqual(result['usage'], {'output_tokens': 2})
                self.assertIsNone(result['final_answer'])
                self.assertIsNotNone(result['tps'])
                self.assertTrue(result['error'])
                self.assertEqual(complete.call_count, 1)
