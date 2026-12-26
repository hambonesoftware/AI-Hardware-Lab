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
