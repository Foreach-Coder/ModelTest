import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from app import create_app

class DubiasTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = create_app(self.tmp.name)
        self.client = self.app.test_client()
        self.base = '/modules/dubias/api/'

    def test_page_available_without_sdk(self):
        self.assertEqual(self.client.get('/modules/dubias/').status_code, 200)

    def test_manual_boundaries(self):
        from modules.dubias.bank import Bank
        detector = Mock(built_at='actual')
        detector.analyze.return_value = {'decision':'partial'}
        with patch.object(Bank, 'load', return_value=detector) as load:
            for values in ([], [{'text':' ', 'expected_count':100}], [{'text':'a'*200001,'expected_count':1}], [{'text':'x','expected_count':True}], [{'text':'x','expected_count':10001}]):
                self.assertEqual(self.client.post(self.base+'analyze', json={'outputs':values}).status_code,400)
            load.assert_not_called()
            values = [{'text':'x'*200000,'expected_count':10000}]
            response = self.client.post(self.base+'analyze',json={'outputs':values,'strict':True})
            self.assertEqual(response.status_code,200)
            detector.analyze.assert_called_once_with(values,strict=False)
            self.assertEqual(response.json['bank_built_at'],'actual')

    def test_bank_failure_prevents_sampling(self):
        from modules.dubias.bank import Bank
        service = self.app.extensions['connections']
        conn = service.create({'name':'API','type':'api','config':{'base_url':'https://example.test/v1','api_key':'secret','protocol':'responses'},'defaults':{'model':'m'}})
        with patch.object(Bank,'load',side_effect=RuntimeError('bank unavailable')), patch('lmfpd.request_sample') as sample:
            response = self.client.post(self.base+'contexts',json={'mode':'api','connection_id':conn['id']})
            self.assertEqual(response.status_code,503)
            sample.assert_not_called()

    def test_update_preserves_cache(self):
        from modules.dubias.bank import Bank
        bank = Bank(self.app.extensions['config_store'])
        bank.cache.parent.mkdir(parents=True)
        bank.cache.write_bytes(b'old')
        self.client.get(self.base+'preferences')
        for failure in ('download','metadata','missing','replace'):
            detector=Mock(built_at='new')
            detector._scorer.models=[('id','Name','f','Family')]
            def download(**options):
                if failure=='download': raise RuntimeError('download')
                if failure!='missing': Path(options['cache']).write_bytes(b'new')
                return object() if failure=='metadata' else detector
            with patch('lmfpd.load',side_effect=download), patch('modules.dubias.bank.os.replace',side_effect=OSError('replace')):
                with self.assertRaises(RuntimeError): bank.update()
            self.assertEqual(bank.cache.read_bytes(),b'old')

    def prepare_context(self, kind='api', protocol='chat_completions', **overrides):
        service=self.app.extensions['connections']
        conn=service.create({'name':'Fixture','type':kind,'config':{'base_url':'http://127.0.0.1:8080/v1','api_key':'fixture-private-key','protocol':protocol} if kind=='api' else {'path':'fixture'},'defaults':{'model':'fixture-model'} if kind!='dsh' else {}}) if kind=='api' else {'id':''}
        from modules.dubias.bank import Bank
        with patch('common.connections.codex.discover_codex',return_value=Mock(path='fixture')),patch('common.connections.dsh.discover_dsh',return_value=Mock(path='fixture')),patch.object(Bank,'load',return_value=Mock(built_at='prepared')),patch.object(service,'inspect',return_value={'available':True}),patch('common.connections.dsh.desktop_configuration',return_value=({'model':'desktop'}, [])),patch('lmfpd.generate_challenges',return_value=[{'id':str(i),'prompt':'Return 100 numbers','expected_count':100} for i in range(3)]):
            response=self.client.post(self.base+'contexts',json={'mode':kind,**({'connection_id':conn['id']} if kind=='api' else {'path':'fixture','model':'fixture-model'} if kind=='codex' else {'path':'fixture'}),**overrides})
        self.assertEqual(response.status_code,200,response.json)
        self.assertNotIn('fixture-private-key',response.get_data(as_text=True))
        return conn,response.json

    def test_real_challenges(self):
        result=self.client.get(self.base+'challenges').json['challenges']
        self.assertEqual(len(result),3)
        self.assertEqual(len({c['expected_count'] for c in result}),3)
        self.assertTrue(all(292<=c['expected_count']<=332 for c in result))

    def test_sdk_json_sse_and_snapshot(self):
        import httpx
        text=','.join(str(i) for i in range(1,101))
        for stream in (False,True):
            conn,context=self.prepare_context(stream=stream)
            self.app.extensions['connections'].update(conn['id'],{'config':{'api_key':'new-secret'}})
            self.app.extensions['connections'].delete(conn['id'])
            def upstream(req):
                self.assertEqual(req.headers['authorization'],'Bearer fixture-private-key')
                if stream:
                    import json
                    body='data: '+json.dumps({'choices':[{'delta':{'content':text+'\n'},'finish_reason':None}]})+'\n\ndata: [DONE]\n\n'
                    return httpx.Response(200,text=body,headers={'content-type':'text/event-stream'})
                return httpx.Response(200,json={'choices':[{'message':{'content':text},'finish_reason':'stop'}]})
            with patch('lmfpd._sampling.client',side_effect=lambda:httpx.Client(transport=httpx.MockTransport(upstream))):
                response=self.client.post(self.base+'probe',json={'context_id':context['context_id'],'challenge_id':'0'})
            self.assertEqual(response.status_code,200,response.json)
            self.assertTrue(response.json['accepted'])
            self.assertEqual(response.json['parsed_numbers'],100)

    def test_protocols(self):
        import httpx
        text=','.join(str(i) for i in range(1,101))
        for protocol,path,body in (
            ('responses','/v1/responses',{'status':'completed','output':[{'type':'message','content':[{'type':'output_text','text':text}]}]}),
            ('messages','/v1/messages',{'stop_reason':'end_turn','content':[{'type':'text','text':text}]}),
            ('gemini','/v1/models/fixture-model:generateContent',{'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':text}]}}]})):
            _,context=self.prepare_context(protocol=protocol)
            def upstream(req):
                self.assertEqual(req.url.path,path)
                return httpx.Response(200,json=body)
            with patch('lmfpd._sampling.client',side_effect=lambda:httpx.Client(transport=httpx.MockTransport(upstream))):
                response=self.client.post(self.base+'probe',json={'context_id':context['context_id'],'challenge_id':'0'})
            self.assertEqual(response.status_code,200,response.json)
            self.assertTrue(response.json['accepted'])

    def test_redaction(self):
        _,context=self.prepare_context()
        with patch('lmfpd.request_sample',return_value={'error':'403 fixture-private-key token=proxy-secret'}):
            response=self.client.post(self.base+'probe',json={'context_id':context['context_id'],'challenge_id':'0'})
        self.assertEqual(response.status_code,502)
        self.assertNotIn('fixture-private-key',response.json['error'])
        self.assertNotIn('proxy-secret',response.json['error'])

    def test_cli_strict_flags_threshold_and_cap(self):
        import lmfpd
        for kind in ('codex','dsh'):
            _,context=self.prepare_context(kind)
            for count,accepted in ((79,False),(80,True),(110,True)):
                with patch.object(self.app.extensions['connections'],'complete',return_value={'text':','.join(str(i) for i in range(1,count+1)),'transport_session_id':'session'}) as complete:
                    response=self.client.post(self.base+'probe',json={'context_id':context['context_id'],'challenge_id':'0'})
                self.assertEqual(response.status_code,200,response.json)
                self.assertEqual(response.json['accepted'],accepted)
                self.assertEqual(len(lmfpd.parse_numbers(response.json['text'])),min(100,count))
                flags=complete.call_args.kwargs['options']
                self.assertTrue(flags['strict_completion'] and flags['reject_tool_events'] and flags['disable_tools'] and flags['isolated_workspace'])
                if kind=='codex': self.assertEqual((flags['ignore_user_config'],flags['ephemeral']),(False,False))
                else: self.assertNotIn('ephemeral',flags)

    def test_expiry_release_and_tampering(self):
        _,context=self.prepare_context()
        body={'context_id':context['context_id'],'challenge_id':'0'}
        for change in ({'prompt':'other'},{'challenge_id':'missing'}):
            with patch('lmfpd.request_sample') as run:
                self.assertEqual(self.client.post(self.base+'probe',json={**body,**change}).status_code,400)
                run.assert_not_called()
        self.assertEqual(self.client.post(self.base+'analyze',json={'context_id':context['context_id'],'outputs':[{'challenge_id':'0','text':'answer','expected_count':99}]}).status_code,400)
        self.client.delete(self.base+'contexts/'+context['context_id'])
        self.assertEqual(self.client.post(self.base+'probe',json=body).status_code,410)
        _,context=self.prepare_context()
        service=self.app.extensions['dubias']
        service.contexts.items[context['context_id']]['touched']-=2101
        self.assertEqual(self.client.post(self.base+'probe',json={'context_id':context['context_id'],'challenge_id':'0'}).status_code,410)

    def test_actual_scoring_version_and_no_detect(self):
        from modules.dubias.bank import Bank
        _,context=self.prepare_context()
        with patch('lmfpd.request_sample',return_value={'state':'complete','text':'1,2,3','count':100}):
            self.client.post(self.base+'probe',json={'context_id':context['context_id'],'challenge_id':'0'})
        detector=Mock(built_at='final-score-version')
        detector.analyze.return_value={'decision':'partial','probability':None,'used_outputs':1}
        with patch.object(Bank,'load',return_value=detector):
            response=self.client.post(self.base+'analyze',json={'context_id':context['context_id'],'outputs':[{'challenge_id':'0'}]})
        self.assertEqual(response.json['bank_built_at'],'final-score-version')
        detector.detect.assert_not_called()
        detector.analyze.assert_called_once_with([{'text':'1,2,3','expected_count':100}],strict=False)

    def test_preferences_invalid_preserved(self):
        good={'schema_version':1,'selected_mode':'api','modes':{'api':{'model':'','concurrency':3}},'source':''}
        self.assertEqual(self.client.put(self.base+'preferences',json=good).status_code,200)
        path=Path(self.tmp.name)/'modules/dubias/config.json'
        original=path.read_bytes()
        for bad in ({**good,'api_key':'secret'},{**good,'schema_version':True},{**good,'modes':{'api':{'concurrency':4}}}):
            self.assertEqual(self.client.put(self.base+'preferences',json=bad).status_code,400)
            self.assertEqual(path.read_bytes(),original)
        path.write_text('{broken',encoding='utf-8')
        self.assertEqual(self.client.get(self.base+'preferences').status_code,400)
        self.assertEqual(path.read_text(),'{broken')

    def test_bank_success_and_local_source(self):
        from modules.dubias.bank import Bank
        bank=Bank(self.app.extensions['config_store'])
        detector=Mock(built_at='new')
        detector._scorer.models=[('id',None,None,None)]
        def load(**options):
            path=Path(options['cache'])
            self.assertFalse(path.exists())
            path.write_bytes(b'new')
            return detector
        with patch('lmfpd.load',side_effect=load):
            result=bank.update()
        self.assertEqual(bank.cache.read_bytes(),b'new')
        self.assertEqual(result['models'][0]['name'],'id')
        self.client.put(self.base+'preferences',json={'schema_version':1,'selected_mode':'manual','modes':{},'source':'local-bank'})
        with patch('lmfpd.load') as load:
            self.assertEqual(self.client.post(self.base+'bank/update').status_code,400)
            load.assert_not_called()

    def test_active_context_survives_cleanup_and_release(self):
        from modules.dubias.contexts import Contexts, Expired
        contexts=Contexts()
        key=contexts.create('snapshot',{},[])
        with contexts.use(key) as context:
            context['touched']-=2200
            contexts.clean()
            self.assertIn(key,contexts.items)
            contexts.release(key)
            self.assertEqual(context['snapshot'],'snapshot')
        with self.assertRaises(Expired):
            with contexts.use(key): pass


    def test_bank_load_and_update_share_lock(self):
        import threading
        from modules.dubias.bank import Bank
        bank=Bank(self.app.extensions['config_store'])
        entered=threading.Event()
        finished=threading.Event()
        def load():
            entered.set()
            bank.load()
            finished.set()
        with patch('lmfpd.load',return_value=Mock()):
            with bank.lock:
                thread=threading.Thread(target=load)
                thread.start()
                self.assertTrue(entered.wait(2))
                self.assertFalse(finished.wait(.05))
            thread.join(2)
        self.assertTrue(finished.is_set())

    def test_sdk_missing_is_service_unavailable(self):
        conn=self.app.extensions['connections'].create({'name':'API','type':'api','config':{'base_url':'https://example.test/v1','api_key':'secret','protocol':'responses'},'defaults':{'model':'m'}})
        with patch('modules.dubias.service.sdk',side_effect=RuntimeError('Dubias 组件未安装')):
            response=self.client.post(self.base+'contexts',json={'mode':'api','connection_id':conn['id']})
        self.assertEqual(response.status_code,503)

    def test_validation_before_request(self):
        service=self.app.extensions['connections']
        conn=service.create({'name':'API','type':'api','config':{'base_url':'https://example.test/v1','api_key':'secret','protocol':'responses'},'defaults':{'model':'m'}})
        for change in ({'timeout':0},{'timeout':601},{'timeout':True},{'stream':'false'},{'concurrency':0},{'retries':1},{'model':[]},{'mode':'codex'}):
            with patch('lmfpd.request_sample') as sample,patch('lmfpd.load') as load:
                response=self.client.post(self.base+'contexts',json={'mode':'api','connection_id':conn['id'],**change})
            self.assertEqual(response.status_code,400,response.json)
            sample.assert_not_called()
            load.assert_not_called()

    def test_sdk_receives_exact_sampling_options(self):
        _,context=self.prepare_context(stream=True,timeout=47,model='override',reasoning_effort='high')
        with patch('lmfpd.request_sample',return_value={'state':'truncated','text':'sample','count':100}) as sample:
            response=self.client.post(self.base+'probe',json={'context_id':context['context_id'],'challenge_id':'0'})
        self.assertEqual(response.status_code,200,response.json)
        config,challenge=sample.call_args.args
        self.assertEqual((config['stream'],config['timeout'],config['model'],config['effort'],config['strict']),(True,47,'override','high',False))
        self.assertEqual(challenge['id'],'0')

    def test_cli_failure_does_not_accept_partial(self):
        from common.connections.errors import StructuredCompletionError, CompletionFailureDetails
        _,context=self.prepare_context('codex')
        with patch.object(self.app.extensions['connections'],'complete',side_effect=StructuredCompletionError('incomplete',details=CompletionFailureDetails(text=','.join(str(i) for i in range(1,400))))):
            response=self.client.post(self.base+'probe',json={'context_id':context['context_id'],'challenge_id':'0'})
        self.assertEqual(response.status_code,502)
        self.assertNotIn('accepted',response.json)

    def test_invalid_catalog(self):
        from modules.dubias.bank import catalog
        for rows in (None,[('x',)],[(123,None,None,None)]):
            detector=Mock(built_at='build')
            detector._scorer.models=rows
            with self.assertRaises(RuntimeError): catalog(detector)

    def test_concurrent_requests_share_module_service(self):
        from concurrent.futures import ThreadPoolExecutor
        import time
        from modules.dubias.service import Dubias
        def delayed(*args):
            time.sleep(.05)
            return Dubias(*args)
        def get_page(_):
            with self.app.test_client() as client:
                return client.get('/modules/dubias/').status_code
        with patch('modules.dubias.routes.Dubias',side_effect=delayed) as constructor:
            with ThreadPoolExecutor(3) as pool:
                self.assertEqual(list(pool.map(get_page,range(3))),[200,200,200])
            self.assertEqual(constructor.call_count,1)

    def test_first_preferences_read_creates_valid_file(self):
        path=Path(self.tmp.name)/'modules/dubias/config.json'
        self.assertFalse(path.exists())
        response=self.client.get(self.base+'preferences')
        self.assertEqual(response.status_code,200)
        self.assertTrue(path.exists())
        import json
        self.assertEqual(json.loads(path.read_text(encoding='utf-8')),response.json)

    def test_api_samples_redacted_but_original_scored_in_context(self):
        import json
        from modules.dubias.bank import Bank
        self.client.get(self.base+'preferences')
        for secret in ('fixture-private-key', 'multiline\n"secret\\value', '17'):
            conn,_=self.prepare_context()
            self.app.extensions['connections'].update(conn['id'],{'config':{'api_key':secret}})
            with patch.object(Bank,'load',return_value=Mock(built_at='prepare')),patch('lmfpd.generate_challenges',return_value=[{'id':'safe-id','prompt':'numbers','expected_count':100}]):
                prepared=self.client.post(self.base+'contexts',json={'mode':'api','connection_id':conn['id']}).json
            key=prepared['context_id']
            raw='1, 17, 23\n'+secret+'\n'+json.dumps(secret)[1:-1]
            for state in ('failed','complete'):
                with patch('lmfpd.request_sample',return_value={'state':state,'text':raw,'count':100}):
                    response=self.client.post(self.base+'probe',json={'context_id':key,'challenge_id':'safe-id'})
                self.assertEqual(response.status_code,200)
                self.assertNotIn(secret,response.json['text'])
                self.assertNotIn(json.dumps(secret)[1:-1],response.json['text'])
                if state=='failed':
                    invalid=self.client.post(self.base+'analyze',json={'context_id':key,'outputs':[{'challenge_id':'safe-id'}]})
                    self.assertEqual(invalid.status_code,400)
            detector=Mock(built_at='actual')
            detector.analyze.return_value={'decision':'partial','evidence':{'reason':raw,'details':[raw,{'text':raw}]}}
            with patch.object(Bank,'load',return_value=detector):
                response=self.client.post(self.base+'analyze',json={'context_id':key,'outputs':[{'challenge_id':'safe-id'}]})
            self.assertEqual(response.status_code,200,response.json)
            detector.analyze.assert_called_once_with([{'text':raw,'expected_count':100}],strict=False)
            self.assertNotIn(secret,response.json['analysis']['evidence']['reason'])
            self.assertNotIn(json.dumps(secret)[1:-1],response.json['analysis']['evidence']['reason'])
            for diagnostic in response.json['analysis']['evidence']['details']:
                self.assertNotIn(secret,str(diagnostic))
            if len(secret)>2:
                self.assertNotIn(secret,response.get_data(as_text=True))
                self.assertNotIn(json.dumps(secret)[1:-1],response.get_data(as_text=True))
            config=Path(self.tmp.name)/'modules/dubias/config.json'
            self.assertNotIn(raw,config.read_text(encoding='utf-8'))
            self.client.delete(self.base+'contexts/'+key)
            self.assertNotIn(key,self.app.extensions['dubias'].contexts.items)


    def test_automatic_analysis_rejects_missing_sample_and_browser_text(self):
        from modules.dubias.bank import Bank
        _,context=self.prepare_context()
        for outputs in ([{'challenge_id':'0'}], [{'challenge_id':'0','text':'forged','expected_count':100}]):
            with patch.object(Bank,'load') as load:
                response=self.client.post(self.base+'analyze',json={'context_id':context['context_id'],'outputs':outputs})
            self.assertEqual(response.status_code,400)
            load.assert_not_called()
        with patch('lmfpd.request_sample',return_value={'state':'complete','text':'1,2,3','count':100}):
            self.client.post(self.base+'probe',json={'context_id':context['context_id'],'challenge_id':'0'})
        with patch.object(Bank,'load') as load:
            response=self.client.post(self.base+'analyze',json={'context_id':context['context_id'],'outputs':[{'challenge_id':'0'},{'challenge_id':'0'}]})
        self.assertEqual(response.status_code,400)
        load.assert_not_called()

    def test_concurrent_samples_remain_bound_to_their_challenges(self):
        from concurrent.futures import ThreadPoolExecutor
        import time
        from modules.dubias.bank import Bank
        _,context=self.prepare_context()
        key=context['context_id']
        def sample(config,challenge):
            time.sleep((3-int(challenge['id']))*.01)
            return {'state':'complete','text':'answer-'+challenge['id'],'count':100}
        def probe(identifier):
            with self.app.test_client() as client:
                return client.post(self.base+'probe',json={'context_id':key,'challenge_id':identifier}).status_code
        with patch('lmfpd.request_sample',side_effect=sample):
            with ThreadPoolExecutor(3) as pool:
                self.assertEqual(list(pool.map(probe,['0','1','2'])),[200,200,200])
        detector=Mock(built_at='actual')
        detector.analyze.return_value={'decision':'partial'}
        with patch.object(Bank,'load',return_value=detector):
            response=self.client.post(self.base+'analyze',json={'context_id':key,'outputs':[{'challenge_id':i} for i in ['2','0','1']]})
        self.assertEqual(response.status_code,200)
        detector.analyze.assert_called_once_with([{'text':'answer-'+i,'expected_count':100} for i in ['2','0','1']],strict=False)
        self.client.delete(self.base+'contexts/'+key)
        self.assertNotIn(key,self.app.extensions['dubias'].contexts.items)
        self.assertEqual(self.client.post(self.base+'analyze',json={'context_id':key,'outputs':[{'challenge_id':'0'}]}).status_code,410)
