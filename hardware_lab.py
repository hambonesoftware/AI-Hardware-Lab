"""Run this module in Pythonista. Hardware and private values remain local."""
import json
import os
import pathlib
import tempfile
import uuid
import ui
import console
import keychain
import dialogs
from objc_util import on_main_thread
from lab_core import GitHub, Result, validate, digest, public_summary, BASELINE
from lab_ble import BLE
KEYCHAIN='AI-Hardware-Lab-v1'
OUTBOX=pathlib.Path(os.path.expanduser('~/Documents/AI-Hardware-Lab-results'))
class Lab(ui.View):
    def __init__(self):
        self.name='AI Hardware Lab'; self.background_color='white'
        self.plan=dict(BASELINE); self.agent=None; self.latest=None; self.busy=False
        self.header=ui.Label(); self.header.text='TOZO NC3 | read-only lab'; self.header.alignment=ui.ALIGN_CENTER
        self.add_subview(self.header); self.buttons=[]
        for title,action in [('Set device UUID',self.configure_device),('Set GitHub token',self.configure_token),
          ('Fetch plan',self.fetch),('Local baseline',self.baseline),('Approve & run',self.run),('Stop',self.stop),
          ('Choose saved result',self.load_local),('Upload summary',self.upload)]:
            b=ui.Button(title=title); b.action=action; b.corner_radius=6; b.background_color='#E6F0FF'
            self.add_subview(b); self.buttons.append(b)
        self.logview=ui.TextView(); self.logview.editable=False; self.logview.font=('Menlo',11); self.add_subview(self.logview)
        self.show_plan()
    def layout(self):
        self.header.frame=(8,8,self.width-16,34)
        w=(self.width-24)/2
        for i,b in enumerate(self.buttons): b.frame=(8+(i%2)*(w+8),50+(i//2)*47,w,40)
        self.logview.frame=(8,244,self.width-16,max(50,self.height-252))
    @on_main_thread
    def report(self,line):
        self.logview.text=(self.logview.text+'\n'+str(line))[-16000:]
    def show_plan(self):
        self.report('Plan: '+json.dumps(self.plan,sort_keys=True)+'\nSHA256: '+digest(self.plan))
    def allowed(self):
        return not self.busy and not (self.agent and self.agent.active)
    def configure_device(self,sender):
        if not self.allowed(): return
        try:
            val=console.input_alert('Device UUID','Enter the known iOS peripheral UUID (saved locally only)')
            keychain.set_password(KEYCHAIN,'device_uuid',str(uuid.UUID(val.strip())))
            self.report('Device target saved locally.')
        except KeyboardInterrupt: pass
        except Exception: self.report('Device UUID was invalid.')
    def configure_token(self,sender):
        if not self.allowed(): return
        try:
            token=console.password_alert('Fine-grained GitHub token','Select only AI-Hardware-Lab; Contents read and write. Keychain only.')
            GitHub(token); keychain.set_password(KEYCHAIN,'token',token)
            self.report('Token saved locally; not tested yet.')
        except KeyboardInterrupt: pass
        except Exception: self.report('Token could not be saved.')
    def client(self):
        return GitHub(keychain.get_password(KEYCHAIN,'token'))
    @ui.in_background
    def fetch(self,sender):
        if not self.allowed(): return
        self.busy=True
        try: self.plan=self.client().fetch(); self.show_plan()
        except Exception as e: self.report('Fetch failed: '+type(e).__name__)
        finally: self.busy=False
    def baseline(self,sender):
        if self.allowed(): self.plan=dict(BASELINE); self.show_plan()
    def run(self,sender):
        if not self.allowed(): return
        value=keychain.get_password(KEYCHAIN,'device_uuid')
        if not value: self.report('Set device UUID first.'); return
        plan=validate(self.plan)
        extra='\nThis only subscribes to notifications; no vendor packet is sent.' if plan['action']=='monitor_notifications' else ''
        try:
            if console.alert('Approve local test?',json.dumps(plan,indent=2)+'\nSHA256: '+digest(plan)+extra,
                             'Run read-only test')!=1: return
        except KeyboardInterrupt: return
        result=Result(plan)
        try:
            self.agent=BLE(result,value,self.completed,self.report)
            self.agent.start()
        except Exception as e:
            result.log('startup_error')
            self.report('Startup error: '+type(e).__name__)
            if self.agent and self.agent.active: self.agent.finish('error')
            else: result.finish('error'); self.completed(result)
    def stop(self,sender):
        if self.agent and self.agent.active: self.agent.finish('stopped')
    @on_main_thread
    def completed(self,result):
        self.latest=result; self.report('Finished: '+result.data['status'])
        try:
            OUTBOX.mkdir(parents=True,exist_ok=True)
            dest=OUTBOX/(result.data['run_id']+'.json')
            with tempfile.NamedTemporaryFile(dir=str(OUTBOX),delete=False) as f:
                f.write(result.bytes()); tmp=f.name
            os.replace(tmp,str(dest)); self.report('Raw local result saved: '+dest.name)
        except Exception as e: self.report('Save failed: '+type(e).__name__)
    def load_local(self,sender):
        if not self.allowed(): return
        files=sorted(OUTBOX.glob('*.json')) if OUTBOX.is_dir() else []
        choices={p.name:p for p in files}
        name=dialogs.list_dialog('Choose saved local result',list(choices)) if choices else None
        if not name: return
        try:
            path=choices[name]
            if path.stat().st_size>262144: raise ValueError()
            saved=json.loads(path.read_text()); result=Result(saved['plan']); result.data=saved
            if saved['run_id']+'.json'!=name: raise ValueError()
            public_summary(result); self.latest=result; self.report('Loaded '+name)
        except Exception: self.report('Saved result is invalid.')
    def upload(self,sender):
        if not self.allowed() or not self.latest: return
        try:
            result=self.latest; summary=public_summary(result)
            msg='PUBLIC repository. Uploads approved experiment, GATT service/characteristic IDs and sanitized event metadata only. No raw bytes, device UUID, token or individual timestamps.\n'+result.data['status']+'; '+str(len(summary['events']))+' events.'
            if console.alert('Publish sanitized summary?',msg,'Publish')!=1: return
            self.send_background(result)
        except KeyboardInterrupt: pass
        except Exception: self.report('Upload unavailable.')
    @ui.in_background
    def send_background(self,result):
        self.busy=True
        try: self.report('Uploaded '+self.client().upload(result))
        except Exception as e: self.report('Upload failed: '+type(e).__name__)
        finally: self.busy=False
    def will_close(self): self.stop(None)
if __name__=='__main__':
    Lab().present('fullscreen')
