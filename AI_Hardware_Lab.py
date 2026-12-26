"""AI Hardware Lab v1.2 — standalone Pythonista edition.
Generated from lab_core.py, lab_ble.py and hardware_lab.py.
No sibling files required. Vendor writes disabled.
"""

# --- lab_core.py ---
"""Portable data validation, local results and constrained GitHub transport."""
import base64
import datetime as dt
import hashlib
import json
import re
import urllib.error
import urllib.request
import uuid

OWNER = 'hambonesoftware'
REPO = 'AI-Hardware-Lab'
PROFILE = 'tozo-nc3'
MAX_PLAN = 16384
MAX_RESULT = 262144
ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z')
SERVICE_ID = re.compile(r'(?:[A-F0-9]{4}|[A-F0-9]{8}|[A-F0-9]{8}(?:-[A-F0-9]{4}){3}-[A-F0-9]{12})\Z')
KEYS = {'schema_version', 'experiment_id', 'profile', 'action'}
BASELINE = {'schema_version': 1, 'experiment_id': 'NC3-001-enumerate', 'profile': PROFILE, 'action': 'enumerate'}

def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat()

def validate(plan):
    if type(plan) is not dict or type(plan.get('schema_version')) is not int or plan['schema_version'] != 1:
        raise ValueError('Unsupported plan schema')
    eid = plan.get('experiment_id')
    if not isinstance(eid, str) or not ID.fullmatch(eid) or plan.get('profile') != PROFILE:
        raise ValueError('Unknown experiment or device profile')
    action = plan.get('action')
    if action == 'enumerate' and set(plan) == KEYS:
        return dict(plan)
    if action == 'monitor_notifications' and set(plan) == KEYS | {'service','characteristic','duration_seconds'}:
        duration = plan['duration_seconds']
        if plan['service'] == 'B610' and plan['characteristic'] == 'B612' and type(duration) is int and 5 <= duration <= 120:
            return dict(plan)
    raise ValueError('Forbidden or malformed action; vendor writes are disabled')

def digest(plan):
    return hashlib.sha256(json.dumps(validate(plan), sort_keys=True, separators=(',', ':')).encode()).hexdigest()

def decode_packet(packet):
    """Local-only tentative Unified TOZO header/payload checksum (not NC3 verified)."""
    data = bytes(packet)
    result = {'hex': data.hex().upper(), 'length': len(data), 'checksum_valid': None}
    if len(data) >= 4:
        group, command, length = data[:3]
        result.update(group=group, command=command, declared_length=length)
        if len(data) == length + 4:
            result['checksum_valid'] = (sum(data[3:-1]) & 255) == data[-1]
    return result

class Result:
    def __init__(self, plan):
        self.plan = validate(plan)
        self.data = {'schema_version':1,'experiment_id':self.plan['experiment_id'],
                     'run_id':str(uuid.uuid4()),'profile':PROFILE,'plan':self.plan,
                     'plan_sha256':digest(self.plan),'started_at':utc(),'status':'running','events':[]}
    def log(self, event, **fields):
        if len(self.data['events']) < 300:
            self.data['events'].append(dict(timestamp=utc(), event=event, **fields))
        else:
            self.data['dropped_events'] = self.data.get('dropped_events',0)+1
    def finish(self, status):
        if self.data['status'] == 'running':
            self.data.update(status=status, finished_at=utc())
    def bytes(self):
        raw = json.dumps(self.data, indent=2).encode()
        if len(raw)>MAX_RESULT:
            raise ValueError('Local result too large')
        return raw

SAFE_EVENTS={'bluetooth_state','target_advertisement','connecting','connected','disconnected_or_failed',
             'service','characteristic','characteristic_discovery_error','notification_monitor_started',
             'notification','notification_error','oversize_notification','bridge_exception','cleanup_error','startup_error'}
SAFE_STATUS={'complete','error','stopped','bluetooth_unavailable','not_found','connect_timeout',
             'discovery_timeout','connection_lost','service_error','no_services','characteristic_error',
             'notification_not_available','subscribe_timeout','subscribe_error'}

def public_summary(result):
    """No device ID, timestamps, RSSI, raw packet bytes, headers, or arbitrary error text."""
    plan=validate(result.plan)
    if result.data.get('status') not in SAFE_STATUS:
        raise ValueError('Result is not a completed diagnostic')
    if result.data['experiment_id'] != plan['experiment_id'] or result.data['plan_sha256'] != digest(plan):
        raise ValueError('Plan mismatch')
    rid = result.data['run_id']
    if str(uuid.UUID(rid)) != rid:
        raise ValueError('Invalid run ID')
    summary={'schema_version':1,'experiment_id':plan['experiment_id'],'profile':PROFILE,'run_id':rid,
             'plan':plan,'plan_sha256':digest(plan),'status':result.data['status'],'events':[],
             'privacy':'public summary; exact timestamps, personal identifiers and raw packet bytes omitted'}
    for item in result.data['events'][:300]:
        event=item.get('event')
        if event not in SAFE_EVENTS:
            continue
        out={'event':event}
        for k in ('service','characteristic'):
            v=item.get(k)
            if isinstance(v,str) and SERVICE_ID.fullmatch(v):
                out[k]=v
        for k in ('attempt','value','properties','seconds','length'):
            v=item.get(k)
            if type(v) is int and 0 <= v <= 65535:
                out[k]=v
        if event=='notification':
            packet=item.get('packet',{})
            length=packet.get('length')
            if type(length) is int and 0<=length<=512:
                out['packet_length']=length
            # Don't share arbitrary proprietary bytes; checksum result only.
            check=packet.get('checksum_valid')
            if type(check) is bool:
                out['candidate_checksum_valid']=check
        summary['events'].append(out)
    count=result.data.get('dropped_events',0)
    if type(count) is int and count>=0:
        summary['dropped_events']=count
    return summary

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url,code,'Redirect rejected',headers,fp)

class GitHub:
    def __init__(self, token):
        if not isinstance(token,str) or not token.strip() or any(x in token for x in '\r\n'):
            raise ValueError('Set a device-local GitHub token first')
        self._token=token
        self._base='https://api.github.com/repos/{}/{}'.format(OWNER,REPO)
        self._http=urllib.request.build_opener(NoRedirect())
    def _request(self,path,method='GET',body=None):
        req=urllib.request.Request(self._base+path,data=None if body is None else json.dumps(body).encode(),
            method=method,headers={'Authorization':'Bearer '+self._token,'Accept':'application/vnd.github+json',
                'X-GitHub-Api-Version':'2022-11-28','Content-Type':'application/json','User-Agent':'AI-Hardware-Lab/1'})
        try:
            with self._http.open(req,timeout=15) as r:
                raw=r.read(1200000)
                if len(raw)>=1200000: raise ValueError('Response too large')
                return json.loads(raw.decode())
        except urllib.error.HTTPError as e:
            raise RuntimeError('GitHub HTTP {}'.format(e.code)) from None
        except (urllib.error.URLError,TimeoutError):
            raise RuntimeError('GitHub connection failed') from None
    def verify(self):
        repo=self._request('')
        if repo.get('full_name') != OWNER+'/'+REPO or repo.get('default_branch')!='main':
            raise ValueError('Unexpected repository or default branch')
    def fetch(self):
        self.verify()
        f=self._request('/contents/tests/pending.json?ref=main')
        if f.get('type')!='file' or f.get('encoding')!='base64' or f.get('size',MAX_PLAN+1)>MAX_PLAN:
            raise ValueError('Invalid pending plan')
        raw=base64.b64decode(f['content'])
        if len(raw)>MAX_PLAN: raise ValueError('Plan too large')
        return validate(json.loads(raw.decode()))
    def upload(self,result):
        self.verify()
        data=public_summary(result)
        payload=json.dumps(data,indent=2).encode()
        if len(payload)>MAX_RESULT: raise ValueError('Summary too large')
        path='results/{}/{}.json'.format(data['experiment_id'],data['run_id'])
        response=self._request('/contents/'+path,'PUT',{'message':'Diagnostic '+data['experiment_id'],
            'content':base64.b64encode(payload).decode(),'branch':'main'})
        if response.get('content',{}).get('path')!=path:
            raise ValueError('Upload not confirmed')
        return path

# --- lab_ble.py ---
"""Pythonista CoreBluetooth bridge. No vendor writes or firmware methods."""
import ctypes
import uuid
import ui
from objc_util import ObjCClass, ObjCInstance, create_objc_class, load_framework, ns, on_main_thread
load_framework('CoreBluetooth')
Central=ObjCClass('CBCentralManager'); CBUUID=ObjCClass('CBUUID'); NSUUID=ObjCClass('NSUUID')
_owners={}
def key(obj):
    # Pythonista bridge versions can expose integer or ctypes pointer values.
    if isinstance(obj,int): return obj
    if isinstance(obj,ctypes.c_void_p): return obj.value
    ptr=getattr(obj,'ptr',None)
    if ptr is None: ptr=ObjCInstance(obj).ptr
    return int(getattr(ptr,'value',ptr))
def bridge(obj, method, *args):
    owner=_owners.get(key(obj))
    if owner and owner.active:
        try: getattr(owner,method)(*args)
        except Exception as exc:
            owner.result.log('bridge_exception',error_type=type(exc).__name__)
            owner.report('Callback error in '+method+': '+type(exc).__name__+': '+str(exc))
            owner.finish('error')
def centralManagerDidUpdateState_(_self,_cmd,c): bridge(_self,'state',ObjCInstance(c))
def centralManager_didDiscoverPeripheral_advertisementData_RSSI_(_self,_cmd,c,p,a,r):
    bridge(_self,'advertisement',ObjCInstance(p),ObjCInstance(r))
def centralManager_didConnectPeripheral_(_self,_cmd,c,p): bridge(_self,'connected',ObjCInstance(p))
def centralManager_didFailToConnectPeripheral_error_(_self,_cmd,c,p,e): bridge(_self,'connection_failed',ObjCInstance(p))
def centralManager_didDisconnectPeripheral_error_(_self,_cmd,c,p,e): bridge(_self,'connection_failed',ObjCInstance(p))
def peripheral_didDiscoverServices_(_self,_cmd,p,e): bridge(_self,'services',ObjCInstance(p),bool(e))
def peripheral_didDiscoverCharacteristicsForService_error_(_self,_cmd,p,s,e):
    bridge(_self,'characteristics',ObjCInstance(p),ObjCInstance(s),bool(e))
def peripheral_didUpdateNotificationStateForCharacteristic_error_(_self,_cmd,p,ch,e):
    bridge(_self,'notification_state',ObjCInstance(p),ObjCInstance(ch),bool(e))
def peripheral_didUpdateValueForCharacteristic_error_(_self,_cmd,p,ch,e):
    bridge(_self,'notification',ObjCInstance(p),ObjCInstance(ch),bool(e))
Delegate=create_objc_class('HardwareLabDelegate_'+uuid.uuid4().hex,methods=[
 centralManagerDidUpdateState_,centralManager_didDiscoverPeripheral_advertisementData_RSSI_,
 centralManager_didConnectPeripheral_,centralManager_didFailToConnectPeripheral_error_,
 centralManager_didDisconnectPeripheral_error_,peripheral_didDiscoverServices_,
 peripheral_didDiscoverCharacteristicsForService_error_,peripheral_didUpdateNotificationStateForCharacteristic_error_,
 peripheral_didUpdateValueForCharacteristic_error_],protocols=['CBCentralManagerDelegate','CBPeripheralDelegate'])
def cuuid(x): return str(x.UUID().UUIDString()).upper()
class BLE:
    def __init__(self,result,device_uuid,finished,report):
        self.result=result; self.device_uuid=str(uuid.UUID(device_uuid)).upper()
        self.finished=finished; self.report=report; self.active=False
        self.central=None; self.delegate=None; self.delegate_id=None; self.p=None; self.target_char=None
        self.pending=set(); self.attempt=0; self.stage=0; self.phase='idle'
    def log(self,event,**fields):
        self.result.log(event,**fields); self.report(event+' '+str(fields))
    def is_target(self,p):
        return str(p.identifier().UUIDString()).upper()==self.device_uuid
    def same(self,p):
        return self.p is not None and key(self.p)==key(p) and self.is_target(p)
    def timer(self,seconds,callback):
        self.stage+=1; stage=self.stage
        @on_main_thread
        def tick():
            if self.active and stage==self.stage: callback()
        ui.delay(tick,seconds)
    @on_main_thread
    def start(self):
        self.active=True; self.phase='power'
        self.report('Initializing Bluetooth delegate...')
        self.delegate=Delegate.new()
        self.delegate_id=key(self.delegate)
        _owners[self.delegate_id]=self
        self.report('Initializing central manager...')
        self.central=Central.alloc().initWithDelegate_queue_options_(self.delegate,None,None)
        if self.phase=='power':
            self.timer(15,lambda:self.finish('bluetooth_unavailable'))
            if int(self.central.state())==5: self.state(self.central)
    def state(self,c):
        if self.central is None: self.central=c
        state=int(c.state()); self.log('bluetooth_state',value=state)
        if state==5 and self.phase=='power': self.find()
        elif state in (2,3,4) and self.phase!='idle': self.finish('bluetooth_unavailable')
    def find(self):
        self.phase='scan'; self.attempt+=1; self.target_char=None; self.pending.clear()
        svc=CBUUID.UUIDWithString_(ns('B610'))
        for p in self.central.retrieveConnectedPeripheralsWithServices_(ns([svc])) or []:
            if self.is_target(p): self.connect(p); return
        ident=NSUUID.alloc().initWithUUIDString_(ns(self.device_uuid))
        try:
            candidates=self.central.retrievePeripheralsWithIdentifiers_(ns([ident]))
            for p in candidates or []:
                if self.is_target(p): self.connect(p); return
        finally: ident.release()
        self.central.scanForPeripheralsWithServices_options_(None,None)
        self.timer(25,lambda:self.finish('not_found'))
    def advertisement(self,p,rssi):
        if self.phase=='scan' and self.is_target(p):
            self.log('target_advertisement',rssi=int(rssi.intValue())); self.connect(p)
    def connect(self,p):
        if self.phase!='scan': return
        self.central.stopScan(); self.phase='connect'; self.p=p; p.retain(); p.setDelegate_(self.delegate)
        self.log('connecting',attempt=self.attempt)
        self.central.connectPeripheral_options_(p,None)
        self.timer(15,lambda:self.finish('connect_timeout'))
    def connected(self,p):
        if not self.same(p) or self.phase!='connect': return
        self.phase='discover'; self.log('connected'); p.discoverServices_(None)
        self.timer(20,lambda:self.finish('discovery_timeout'))
    def connection_failed(self,p):
        if not self.same(p): return
        self.log('disconnected_or_failed',attempt=self.attempt)
        if self.attempt<2 and self.phase in ('connect','discover'):
            self.phase='retry'; self.p.setDelegate_(None); self.p.release(); self.p=None; self.timer(2,self.find)
        else: self.finish('connection_lost')
    def services(self,p,error):
        if not self.same(p) or self.phase!='discover': return
        if error: self.finish('service_error'); return
        services=list(p.services() or [])
        if not services: self.finish('no_services'); return
        self.pending={key(s) for s in services}
        for s in services:
            self.log('service',service=cuuid(s))
            p.discoverCharacteristics_forService_(None,s)
    def characteristics(self,p,s,error):
        if not self.same(p) or self.phase!='discover' or key(s) not in self.pending: return
        self.pending.remove(key(s)); service=cuuid(s)
        if error:
            self.log('characteristic_discovery_error',service=service); self.finish('characteristic_error'); return
        for ch in s.characteristics() or []:
            uid=cuuid(ch); props=int(ch.properties())
            self.log('characteristic',service=service,characteristic=uid,properties=props)
            if service=='B610' and uid=='B612' and props & 0x30: self.target_char=ch
        if not self.pending:
            if self.result.plan['action']=='enumerate': self.finish('complete')
            elif self.target_char is not None:
                self.phase='subscribe'; p.setNotifyValue_forCharacteristic_(True,self.target_char)
                self.timer(10,lambda:self.finish('subscribe_timeout'))
            else: self.finish('notification_not_available')
    def is_notification(self,p,ch):
        return self.same(p) and self.target_char is not None and key(ch)==key(self.target_char) and cuuid(ch)=='B612'
    def notification_state(self,p,ch,error):
        if self.phase!='subscribe' or not self.is_notification(p,ch): return
        if error or not ch.isNotifying(): self.finish('subscribe_error'); return
        self.phase='monitor'; duration=self.result.plan['duration_seconds']
        self.log('notification_monitor_started',seconds=duration); self.timer(duration,lambda:self.finish('complete'))
    def notification(self,p,ch,error):
        if self.phase!='monitor' or not self.is_notification(p,ch): return
        if error: self.log('notification_error'); return
        value=ch.value()
        if value is None: return
        size=int(value.length())
        if size>512: self.log('oversize_notification',length=size); return
        data=ctypes.string_at(value.bytes(),size) if size else b''
        self.log('notification',service='B610',characteristic='B612',packet=decode_packet(data))
    @on_main_thread
    def finish(self,status):
        if not self.active: return
        old=self.phase; self.active=False; self.phase='idle'; self.stage+=1; self.result.finish(status)
        try:
            if self.central is not None:
                self.central.stopScan()
                if self.p is not None:
                    if old in ('monitor','subscribe') and self.target_char is not None:
                        self.p.setNotifyValue_forCharacteristic_(False,self.target_char)
                    self.p.setDelegate_(None); self.central.cancelPeripheralConnection_(self.p)
                self.central.setDelegate_(None)
        except Exception: self.result.log('cleanup_error')
        finally:
            if self.delegate_id is not None: _owners.pop(self.delegate_id,None)
            self.delegate_id=None
            if self.p is not None:
                try: self.p.release()
                except Exception: self.result.log('cleanup_error')
                self.p=None
            # defer release until the delegate callback stack unwinds
            central,delegate=self.central,self.delegate; self.central=None; self.delegate=None
            @on_main_thread
            def release():
                for obj in (central,delegate):
                    if obj is not None:
                        try: obj.release()
                        except Exception: pass
            try: ui.delay(release,1)
            finally: self.finished(self.result)

# --- hardware_lab.py ---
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
