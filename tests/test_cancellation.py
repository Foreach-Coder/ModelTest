import subprocess
import sys
import threading
import time
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch, Mock
from common.config.store import ConfigStore
from common.connections.service import ConnectionService

class CancellationTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.service=ConnectionService(ConfigStore(self.temp.name))
    def snapshot(self,kind):
        if kind!='api':
            from common.connections.service import ConnectionSnapshot, freeze
            with patch(f'common.connections.{kind}.discover_{kind}',return_value=Mock(path=kind+'.exe')),patch('common.connections.dsh._desktop_model_selection',return_value=None): snapshot=self.service.resolve_local(kind)
            return ConnectionSnapshot(snapshot.id,snapshot.name,kind,snapshot.config,freeze({'model':'m'} if kind=='codex' else {}))
        row=self.service.create({'name':'x','type':kind,'config':{'base_url':'https://test.invalid','protocol':'responses'} if kind=='api' else {},'defaults':{'model':'m'} if kind!='dsh' else {}})
        with patch('common.connections.dsh._desktop_model_selection',return_value=None): return self.service.resolve(row['id'])
    def test_precancelled_public_calls_never_launch(self):
        signal=threading.Event(); signal.set()
        for kind in ('api','codex','dsh'):
            with patch('subprocess.Popen') as launch:
                with self.assertRaisesRegex(RuntimeError,'取消'): self.service.complete(self.snapshot(kind),'p',cancel_event=signal)
                launch.assert_not_called()
    def test_cancel_reclaims_controlled_local_worker_for_every_transport(self):
        from common.connections import codex,dsh
        real_popen=subprocess.Popen
        for kind in ('api','codex','dsh'):
            with self.subTest(kind=kind):
                signal=threading.Event(); processes=[]
                def launch(*args,**kwargs):
                    if args and isinstance(args[0], list) and args[0][0] == 'taskkill':
                        return real_popen(*args, **kwargs)
                    process=real_popen([sys.executable,'-c','import sys,time; sys.stdin.read(); time.sleep(30)'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8')
                    processes.append(process)
                    threading.Timer(.15,signal.set).start()
                    return process
                with patch('subprocess.Popen',side_effect=launch),patch.object(codex,'discover_codex',return_value=codex.CodexRuntime('x','test','1')),patch.object(codex,'_check_login'),patch.object(dsh,'discover_dsh',return_value=dsh.DshRuntime('x','test','1')):
                    start=time.monotonic()
                    with self.assertRaisesRegex(RuntimeError,'取消'): self.service.complete(self.snapshot(kind),'p',cancel_event=signal)
                self.assertLess(time.monotonic()-start,5)
                self.assertIsNotNone(processes[0].poll())
