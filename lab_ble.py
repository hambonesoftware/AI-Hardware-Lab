"""Pythonista CoreBluetooth bridge. No vendor writes or firmware methods."""
import ctypes
import uuid
import ui
from objc_util import ObjCClass, ObjCInstance, create_objc_class, load_framework, ns, on_main_thread
from lab_core import decode_packet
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
