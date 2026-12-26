"""Run the generated distribution using the same host UI harness."""
import ast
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

if __name__ == '__main__':
    unittest.main()
