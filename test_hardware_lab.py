"""Host mocks enforce Pythonista UI/interpreter separation; no real BLE/net."""
import importlib.util
import pathlib
import runpy
import sys
import tempfile
import types
import unittest
from collections import deque
from unittest.mock import patch
from lab_core import BASELINE, Result, digest

class Harness:
    def __init__(self):
        self.thread='main'; self.queue=deque(); self.dialogs=[]; self.ble=[]
        self.uploaded=[]; self.presented=[]; self.alert_answer=1
        self.alert_hook=None; self.fetch_hook=None; self.upload_hook=None
        self.saved={'device_uuid':'00000000-0000-4000-8000-000000000001','token':'test-token'}
        h=self
        class Element:
            def __init__(self,**kw): self.text=''; self.__dict__.update(kw)
        class View(Element):
            width=400; height=800
            def add_subview(self,view): pass
            def present(self,style): h.presented.append((self,style))
        def on_main_thread(fn):
            def wrapper(*args,**kwargs):
                old=h.thread; h.thread='main'
                try: return fn(*args,**kwargs)
                finally: h.thread=old
            return wrapper
        def in_background(fn):
            def wrapper(*args,**kwargs):
                h.queue.append(lambda:fn(*args,**kwargs))
            return wrapper
        def require_bg():
            if h.thread!='background': raise AssertionError('Blocking operation on UI thread')
        def alert(title,msg,button,**kw):
            require_bg(); h.dialogs.append((title,msg,button))
            if h.alert_hook: h.alert_hook()
            if isinstance(h.alert_answer,BaseException): raise h.alert_answer
            return h.alert_answer
        def input_alert(*a): require_bg(); return h.saved['device_uuid']
        def password_alert(*a): require_bg(); return 'test-token'
        def list_dialog(*a): require_bg(); return a[1][0]
        class FakeBLE:
            def __init__(self,result,value,finished,report):
                if h.thread!='main': raise AssertionError('BLE created off main')
                self.active=False; self.result=result; self.finished=finished
                h.ble.append(self)
            def start(self):
                if h.thread!='main': raise AssertionError('BLE started off main')
                self.active=True
            def finish(self,status):
                if h.thread!='main': raise AssertionError('BLE stopped off main')
                if self.active:
                    self.active=False; self.result.finish(status); self.finished(self.result)
        class FakeGitHub:
            def __init__(self,token): require_bg(); self.token=token
            def fetch(self):
                require_bg()
                if h.fetch_hook: h.fetch_hook()
                return dict(BASELINE,experiment_id='NC3-fetched')
            def upload(self,result):
                require_bg()
                if h.upload_hook: h.upload_hook()
                h.uploaded.append(result); return 'results/mock.json'
        def kp_get(service,name): require_bg(); return h.saved.get(name)
        def kp_set(service,name,val): require_bg(); h.saved[name]=val
        self.modules={
            'ui':types.SimpleNamespace(View=View,Label=Element,Button=Element,TextView=Element,ALIGN_CENTER=1,in_background=in_background),
            'objc_util':types.SimpleNamespace(on_main_thread=on_main_thread),
            'console':types.SimpleNamespace(alert=alert,input_alert=input_alert,password_alert=password_alert),
            'dialogs':types.SimpleNamespace(list_dialog=list_dialog),
            'keychain':types.SimpleNamespace(get_password=kp_get,set_password=kp_set),
            'lab_ble':types.SimpleNamespace(BLE=FakeBLE),
        }
        self.FakeGitHub=FakeGitHub
    def drain(self):
        while self.queue:
            old=self.thread; self.thread='background'
            try: self.queue.popleft()()
            finally: self.thread=old
    def main(self,fn):
        old=self.thread; self.thread='main'
        try: return fn()
        finally: self.thread=old

class HardwareUITests(unittest.TestCase):
    def setUp(self):
        self.h=Harness(); self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        stubs=patch.dict(sys.modules,self.h.modules); stubs.start(); self.addCleanup(stubs.stop)
        path=pathlib.Path(__file__).with_name('hardware_lab.py')
        spec=importlib.util.spec_from_file_location('hardware_lab_under_test',str(path))
        self.mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(self.mod)
        self.mod.GitHub=self.h.FakeGitHub; self.mod.OUTBOX=pathlib.Path(self.temp.name)
        self.app=self.mod.Lab()
    def click(self,label):
        next(b for b in self.app.buttons if b.title==label).action(None)
    def make_result(self):
        r=Result(BASELINE); r.finish('complete'); self.app.latest=r; return r
    def test_entry_point(self):
        runpy.run_path(str(pathlib.Path(__file__).with_name('hardware_lab.py')),run_name='__main__')
        self.assertEqual(self.h.presented[-1][1],'fullscreen')
    def test_approval_snapshot_and_duplicate_click(self):
        self.click('Approve & run'); self.click('Approve & run'); self.click('Fetch plan')
        self.assertEqual(len(self.h.queue),1); self.assertEqual(self.h.ble,[])
        self.h.drain(); self.assertEqual(len(self.h.dialogs),1); self.assertEqual(len(self.h.ble),1)
        self.assertIn(digest(BASELINE),self.h.dialogs[0][1]); self.assertTrue(self.h.ble[0].active)
        self.click('Stop'); self.assertFalse(self.h.ble[0].active)
        self.assertEqual(self.app.latest.data['status'],'stopped'); self.assertTrue(self.app.allowed())
    def test_dialog_cancel_and_retry(self):
        self.h.alert_answer=KeyboardInterrupt()
        self.click('Approve & run'); self.h.drain(); self.assertEqual([],self.h.ble); self.assertTrue(self.app.allowed())
        self.h.alert_answer=1; self.click('Approve & run'); self.h.drain(); self.assertEqual(1,len(self.h.ble))
    def test_stop_during_confirmation(self):
        self.h.alert_hook=lambda:self.h.main(lambda:self.click('Stop'))
        self.click('Approve & run'); self.h.drain(); self.assertEqual([],self.h.ble); self.assertTrue(self.app.allowed())
    def test_close_during_confirmation(self):
        self.h.alert_hook=lambda:self.h.main(self.app.will_close)
        self.click('Approve & run'); self.h.drain(); self.assertEqual([],self.h.ble); self.assertFalse(self.app.allowed())
    def test_close_before_any_scheduled_work(self):
        self.click('Set GitHub token'); self.app.will_close(); self.h.drain(); self.assertEqual([],self.h.dialogs)
    def test_network_fetch_and_close_discard(self):
        self.h.fetch_hook=lambda:self.h.main(self.app.will_close)
        self.click('Fetch plan'); self.h.drain(); self.assertEqual(BASELINE,self.app.plan)
    def test_upload_warning_and_consent(self):
        self.make_result(); self.h.alert_answer=KeyboardInterrupt()
        self.click('Upload summary'); self.h.drain(); self.assertEqual([],self.h.uploaded)
        self.h.alert_answer=1
        self.click('Upload summary'); self.click('Upload summary'); self.h.drain()
        self.assertEqual(1,len(self.h.uploaded)); self.assertIn('attribution',self.h.dialogs[-1][1]); self.assertIn('upload time',self.h.dialogs[-1][1]); self.assertIn('PUBLIC',self.h.dialogs[-1][1])
    def test_upload_close_during_approval(self):
        self.make_result(); self.h.alert_hook=lambda:self.h.main(self.app.will_close)
        self.click('Upload summary'); self.h.drain(); self.assertEqual([],self.h.uploaded)
    def test_upload_already_claimed_can_complete_after_close(self):
        self.make_result(); self.h.upload_hook=lambda:self.h.main(self.app.will_close)
        self.click('Upload summary'); self.h.drain(); self.assertEqual(1,len(self.h.uploaded)); self.assertFalse(self.app.allowed())
    def test_close_stops_and_preserves_result(self):
        self.click('Approve & run'); self.h.drain(); self.app.will_close()
        self.assertFalse(self.h.ble[0].active); self.assertEqual('stopped',self.app.latest.data['status'])
        self.assertEqual(1,len(list(self.mod.OUTBOX.glob('*.json'))))
    def test_saved_result_dialog_and_config_are_background(self):
        r=self.make_result(); self.app.completed(r); self.app.latest=None
        self.click('Choose saved result'); self.h.drain(); self.assertEqual(r.data['run_id'],self.app.latest.data['run_id'])
        self.click('Set device UUID'); self.h.drain(); self.click('Set GitHub token'); self.h.drain()
        self.assertIn('Token saved locally',self.app.logview.text)

if __name__=='__main__': unittest.main()
