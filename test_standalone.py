"""Run the generated distribution using the same host UI harness."""
import ast
import ctypes
import types
import importlib.util
import pathlib
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch
import test_hardware_lab as harness

class StandaloneTests(harness.HardwareUITests):
    def setUp(self):
        self.h = harness.Harness()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        objc = self.h.modules['objc_util']
        objc.ObjCClass = lambda name: object()
        objc.ObjCInstance = lambda obj: obj
        objc.create_objc_class = lambda *a, **k: object()
        objc.load_framework = lambda framework: None
        objc.ns = lambda x: x
        stubs = patch.dict(sys.modules, self.h.modules)
        stubs.start()
        self.addCleanup(stubs.stop)
        self.path = pathlib.Path(__file__).with_name('AI_Hardware_Lab.py')
        spec = importlib.util.spec_from_file_location('standalone_under_test', str(self.path))
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        self.mod.GitHub = self.h.FakeGitHub
        self.native_ble = self.mod.BLE
        self.mod.BLE = self.h.modules['lab_ble'].BLE
        self.mod.OUTBOX = pathlib.Path(self.temp.name)
        self.app = self.mod.Lab()

    def test_entry_point(self):
        runpy.run_path(str(self.path), run_name='__main__')
        self.assertEqual(self.h.presented[-1][1], 'fullscreen')

    def test_no_sibling_imports(self):
        tree = ast.parse(self.path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                self.assertNotIn(node.module, ('lab_core', 'lab_ble', 'hardware_lab'))
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name, ('lab_core', 'lab_ble', 'hardware_lab'))

    def test_core_equivalence(self):
        from lab_core import BASELINE, digest, decode_packet
        self.assertEqual(self.mod.digest(self.mod.BASELINE), digest(BASELINE))
        self.assertEqual(self.mod.decode_packet(b'\x00\x01\x00\x00'),
                         decode_packet(b'\x00\x01\x00\x00'))
        with self.assertRaises(ValueError):
            self.mod.validate(dict(self.mod.BASELINE, action='write'))

    def test_pointer_keys(self):
        for value in (42, ctypes.c_void_p(42), types.SimpleNamespace(ptr=42),
                      types.SimpleNamespace(ptr=ctypes.c_void_p(42))):
            self.assertEqual(self.mod.key(value),42)

    def test_native_bridge_start_finish_with_integer_pointer(self):
        released=[]
        class Delegate:
            ptr=42
            def release(self): released.append('delegate')
        class Central:
            def initWithDelegate_queue_options_(self,delegate,queue,opts): return self
            def state(self): return 0
            def stopScan(self): pass
            def setDelegate_(self,d): pass
            def release(self): released.append('central')
        self.mod.Delegate=types.SimpleNamespace(new=Delegate)
        self.mod.Central=types.SimpleNamespace(alloc=Central)
        self.mod.ui.delay=lambda fn,seconds: fn() if seconds==1 else None
        result=self.mod.Result(self.mod.BASELINE)
        outcomes=[]
        agent=self.native_ble(result,self.h.saved['device_uuid'],outcomes.append,lambda line:None)
        agent.start()
        self.assertTrue(agent.active)
        self.assertIs(self.mod._owners[42],agent)
        agent.finish('stopped')
        self.assertEqual(outcomes,[result])
        self.assertNotIn(42,self.mod._owners)
        self.assertEqual(released,['central','delegate'])

    def test_startup_error_still_saves_result(self):
        class BadDelegate:
            ptr=42
            def release(self): pass
        class BadCentral:
            def initWithDelegate_queue_options_(self,*a):
                raise AttributeError('simulated missing method')
        self.mod.Delegate=types.SimpleNamespace(new=BadDelegate)
        self.mod.Central=types.SimpleNamespace(alloc=BadCentral)
        self.mod.ui.delay=lambda fn,seconds: fn() if seconds==1 else None
        self.mod.BLE=self.native_ble
        self.click('Approve & run')
        self.h.drain()
        self.assertEqual('error',self.app.latest.data['status'])
        self.assertIn('simulated missing method',self.app.logview.text)
        self.assertTrue(self.app.allowed())
        self.assertEqual(1,len(list(self.mod.OUTBOX.glob('*.json'))))
        self.assertNotIn(42,self.mod._owners)

if __name__ == '__main__':
    unittest.main()
