from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/python'))
import research_storage_io as io


class ReceiptTests(unittest.TestCase):
    def test_transient_lock_retries_and_publishes_valid_json(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'progress.json'
            replace = io.os.replace
            calls = []

            def transient(a, b):
                calls.append(1)
                if len(calls) < 3:
                    raise PermissionError('reader lock')
                replace(a, b)

            with patch.object(io.os, 'replace', side_effect=transient):
                io.save(p, {'completed': 7}, pause=0)
            self.assertEqual(io.read(p), {'completed': 7})
            self.assertEqual(len(calls), 3)

    def test_persistent_lock_preserves_last_good_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'progress.json'
            io.save(p, {'completed': 1})
            with patch.object(io.os, 'replace', side_effect=PermissionError('locked')):
                with self.assertRaises(PermissionError):
                    io.save(p, {'completed': 2}, attempts=2, pause=0)
            self.assertEqual(io.read(p), {'completed': 1})


if __name__ == '__main__':
    unittest.main()
