import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/python'))
from run_bareun33_common_audit_recovery import save_retry, ProgressWriter


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=str(Path(__file__).resolve().parents[1] / 'work'))
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'STATE.json'
        self.path.write_text('{"old":true}', encoding='utf-8')

    def error(self, code):
        exc = PermissionError('synthetic file conflict')
        exc.winerror = code
        return exc

    def test_atomic_success(self):
        self.assertEqual(save_retry(self.path, {'new': True}), 0)
        self.assertEqual(json.loads(self.path.read_text()), {'new': True})
        self.assertEqual(list(self.path.parent.glob('*.partial')), [])

    def test_three_retryable_errors(self):
        errors = [self.error(x) for x in (5, 32, 33)]
        def replace(src, dst):
            if errors:
                self.assertEqual(json.loads(self.path.read_text()), {'old': True})
                raise errors.pop(0)
            os.replace(src, dst)
        self.assertEqual(save_retry(self.path, {'new': True}, replace=replace, sleep=lambda _: None), 3)

    def test_permanent_error_preserves_old_and_temp(self):
        calls = []
        def replace(*args):
            calls.append(1)
            raise self.error(5)
        with self.assertRaises(PermissionError):
            save_retry(self.path, {'new': True}, replace=replace, sleep=lambda _:None, delays=(0,0))
        self.assertEqual(len(calls), 3)
        self.assertEqual(json.loads(self.path.read_text()), {'old': True})
        self.assertEqual(len(list(self.path.parent.glob('*.partial'))), 1)

    def test_unrelated_error_not_retried(self):
        calls=[]
        def replace(*args):
            calls.append(1)
            raise OSError('disk failure')
        with self.assertRaises(OSError):
            save_retry(self.path, {}, replace=replace, sleep=lambda _:None)
        self.assertEqual(len(calls), 1)

    @unittest.skipUnless(os.name == 'nt', 'Windows sharing semantics')
    def test_real_windows_sharing_lock_retry(self):
        kernel=ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateFileW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
        kernel.CreateFileW.restype=wintypes.HANDLE
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        # Read+write sharing but no delete sharing prevents replacement.
        handle=kernel.CreateFileW(str(self.path),0x80000000,3,None,3,0,None)
        self.assertNotEqual(handle, ctypes.c_void_p(-1).value)
        seen=[]
        def replace(src,dst):
            try: os.replace(src,dst)
            except OSError as exc:
                seen.append(exc.winerror)
                raise
        timer=threading.Timer(0.3, lambda: kernel.CloseHandle(handle))
        timer.start()
        try:
            count=save_retry(self.path, {'new': True}, replace=replace)
        finally:
            timer.join()
        self.assertGreater(count,0)
        self.assertTrue(all(x in (5,32,33) for x in seen))
        self.assertEqual(json.loads(self.path.read_text()), {'new': True})

    def test_state_throttling_and_terminal_status(self):
        clock=[0.0]; writes=[]
        writer=ProgressWriter(save=lambda p,v: writes.append(v) or 0,monotonic=lambda:clock[0])
        writer(self.path.parent,'running',{},audited_sources=1)
        clock[0]=2
        writer(self.path.parent,'running',{},audited_sources=2)
        clock[0]=11
        writer(self.path.parent,'running',{},audited_sources=3)
        writer(self.path.parent,'failed',{})
        self.assertEqual([x['status'] for x in writes],['running','running','failed'])
        self.assertEqual(writes[1]['audited_sources'],3)


if __name__ == '__main__':
    unittest.main()
