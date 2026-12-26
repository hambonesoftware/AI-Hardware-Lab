"""Pythonista UI. Dialogs and network operations run on the interpreter thread."""
import copy
import json
import os
import pathlib
import tempfile
import threading
import traceback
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

class _Job:
    def __init__(self, kind):
        self.kind=kind
        self.cancelled=False
        self.submitted=False

class Lab(ui.View):
    def __init__(self):
        self.name='AI Hardware Lab'; self.background_color='white'
        self.plan=dict(BASELINE); self.agent=None; self.latest=None
        self._lock=threading.RLock(); self._job=None; self._closed=False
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
        if self._closed: return
        self.logview.text=(self.logview.text+'\n'+str(line))[-16000:]

    def show_plan(self):
        self.report('Plan: '+json.dumps(self.plan,sort_keys=True)+'\nSHA256: '+digest(self.plan))

    def allowed(self):
        # Called only from UI callbacks or main-thread dispatches.
        with self._lock:
            return not self._closed and self._job is None and not (self.agent and self.agent.active)

    def _current(self,job):
        with self._lock:
            return not self._closed and self._job is job and not job.cancelled

    def _claim_submit(self,job):
        # Atomic point after which a local setting or a network commit is in flight.
        with self._lock:
            if not self._current(job) or job.submitted: return False
            job.submitted=True
            return True

    def _begin(self,kind,operation,*args):
        # Reserve on main BEFORE scheduling the background worker so two taps
        # cannot queue two dialogs or uploads while the interpreter is busy.
        with self._lock:
            if not self.allowed(): return
            job=_Job(kind); self._job=job
        try: self._worker(job,operation,args)
        except Exception as e:
            self._end(job); self.report('Could not schedule '+kind+': '+type(e).__name__)

    @ui.in_background
    def _worker(self,job,operation,args):
        try:
            if self._current(job): operation(job,*args)
        except KeyboardInterrupt:
            # Pythonista console dialogs raise KeyboardInterrupt for Cancel.
            pass
        except Exception as e:
            self.report(job.kind+' failed: '+type(e).__name__)
        finally:
            self._end(job)

    @on_main_thread
    def _end(self,job):
        with self._lock:
            if self._job is job: self._job=None

    def configure_device(self,sender): self._begin('Device configuration',self._configure_device)

    def _configure_device(self,job):
        val=console.input_alert('Device UUID','Enter the known iOS peripheral UUID (saved locally only)')
        value=str(uuid.UUID(val.strip()))
        if self._claim_submit(job):
            keychain.set_password(KEYCHAIN,'device_uuid',value)
            self.report('Device target saved locally.')

    def configure_token(self,sender): self._begin('Token configuration',self._configure_token)

    def _configure_token(self,job):
        token=console.password_alert('Fine-grained GitHub token','Select only AI-Hardware-Lab; Contents read and write. Keychain only.')
        GitHub(token)
        if self._claim_submit(job):
            keychain.set_password(KEYCHAIN,'token',token)
            self.report('Token saved locally; not tested yet.')

    def client(self): return GitHub(keychain.get_password(KEYCHAIN,'token'))

    def fetch(self,sender): self._begin('Fetch',self._fetch)

    def _fetch(self,job):
        plan=validate(self.client().fetch())
        self._apply_plan(job,plan)

    @on_main_thread
    def _apply_plan(self,job,plan):
        if self._current(job):
            self.plan=dict(plan); self.show_plan()

    def baseline(self,sender):
        if self.allowed(): self.plan=dict(BASELINE); self.show_plan()

    def run(self,sender):
        if not self.allowed(): return
        try: plan=validate(self.plan)
        except Exception:
            self.report('Invalid or forbidden plan.'); return
        self._begin('Run',self._approve_run,plan)

    def _approve_run(self,job,plan):
        value=keychain.get_password(KEYCHAIN,'device_uuid')
        if not value: self.report('Set device UUID first.'); return
        value=str(uuid.UUID(value))
        if not self._current(job): return
        extra='\nThis only subscribes to notifications; no vendor packet is sent.' if plan['action']=='monitor_notifications' else ''
        if console.alert('Approve local test?',json.dumps(plan,indent=2)+'\nSHA256: '+digest(plan)+extra,
                         'Run read-only test',hide_cancel_button=False)!=1: return
        self._launch(job,plan,value)

    @on_main_thread
    def _launch(self,job,plan,value):
        # Recheck approval job on the same main thread that owns BLE lifecycle.
        # A stop/close between the dialog and this dispatch cannot start BLE.
        if not self._current(job): return
        result=Result(plan); self.agent=None
        try:
            self.agent=BLE(result,value,self.completed,self.report)
            self.agent.start()
        except Exception as e:
            result.log('startup_error')
            frames=traceback.extract_tb(e.__traceback__)
            location=' > '.join(f.name+':'+str(f.lineno) for f in frames[-4:])
            self.report('Startup error: '+type(e).__name__+': '+str(e)+'\n'+location)
            if self.agent and self.agent.active:
                try: self.agent.finish('error')
                except Exception as cleanup:
                    self.report('Cleanup error: '+type(cleanup).__name__)
                    result.finish('error'); self.completed(result)
            else: result.finish('error'); self.completed(result)

    def stop(self,sender):
        with self._lock:
            job=self._job
            if job and not job.submitted: job.cancelled=True
        if self.agent and self.agent.active:
            self.agent.finish('stopped')
        elif job and job.submitted:
            self.report('Approved operation already in flight; it may still finish.')
        elif job:
            self.report('Pending action cancelled. Dismiss any open dialog to continue.')

    @on_main_thread
    def completed(self,result):
        self.latest=result; self.report('Finished: '+result.data['status'])
        # Save locally even when close triggered the completion. No upload here.
        tmp=None
        try:
            OUTBOX.mkdir(parents=True,exist_ok=True)
            dest=OUTBOX/(result.data['run_id']+'.json')
            with tempfile.NamedTemporaryFile(dir=str(OUTBOX),delete=False) as f:
                tmp=f.name; f.write(result.bytes())
            os.replace(tmp,str(dest)); tmp=None
            self.report('Raw local result saved: '+dest.name)
        except Exception as e: self.report('Save failed: '+type(e).__name__)
        finally:
            if tmp is not None:
                try: os.unlink(tmp)
                except OSError: pass

    def load_local(self,sender): self._begin('Load',self._load_local)

    def _load_local(self,job):
        files=sorted(OUTBOX.glob('*.json')) if OUTBOX.is_dir() else []
        choices={p.name:p for p in files}
        if not choices: self.report('No saved results.'); return
        if not self._current(job): return
        name=dialogs.list_dialog('Choose saved local result',list(choices))
        if not name or not self._current(job): return
        path=choices[name]
        if path.stat().st_size>262144: raise ValueError('Result too large')
        saved=json.loads(path.read_text()); result=Result(saved['plan']); result.data=saved
        if saved['run_id']+'.json'!=name: raise ValueError('Invalid result name')
        public_summary(result)
        self._apply_result(job,result)

    @on_main_thread
    def _apply_result(self,job,result):
        if self._current(job):
            self.latest=result; self.report('Loaded '+result.data['run_id']+'.json')

    def upload(self,sender):
        if not self.allowed() or not self.latest: return
        self._begin('Upload',self._approve_upload,copy.deepcopy(self.latest))

    def _approve_upload(self,job,result):
        summary=public_summary(result)
        msg=('PUBLIC repository. Uploads approved experiment, GATT service/characteristic IDs and sanitized event metadata only. '
             'No raw bytes, device UUID, token or individual event timestamps. GitHub commit history can publicly reveal your '
             'GitHub account attribution (including commit author information) and the upload time. Public copies may persist.\n'
             +result.data['status']+'; '+str(len(summary['events']))+' events.')
        if not self._current(job): return
        if console.alert('Publish sanitized summary?',msg,'Publish',hide_cancel_button=False)!=1: return
        if self._claim_submit(job):
            self.report('Publishing approved summary...')
            self.report('Uploaded '+self.client().upload(result))

    def will_close(self):
        with self._lock:
            self._closed=True
            if self._job is not None and not self._job.submitted: self._job.cancelled=True
        if self.agent and self.agent.active: self.agent.finish('stopped')

if __name__=='__main__':
    Lab().present('fullscreen')
