import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import subprocess

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/python"))
import run_bareun33_common_source as r
from test_bareun33_common_source import fixture


class RunnerTests(unittest.TestCase):
    def setup_case(self, folder):
        root = Path(folder)
        entry = dict(corpus="seoul", source_file="synthetic",
                     baseline_relative="base", supplement_relative="supplement",
                     baseline_receipt_sha256="base-sha", supplement_receipt_sha256="supplement-sha")
        tables, counts = r.c.adapt("seoul", "synthetic", *fixture(), "supplement")
        contract = dict(sources=[entry], parents={}, code_sha256=r.code_hashes(),
                        minimum_free_gib=0)
        return root, entry, tables, counts, contract

    def test_completed_receipt_reused_without_regeneration(self):
        with tempfile.TemporaryDirectory() as folder:
            root, entry, tables, counts, contract = self.setup_case(folder)
            out = root / "output"
            with patch.object(r.c, "load_source", return_value=(tables, counts, [])):
                first, reused = r.process_source(root, out, entry, "contract")
            self.assertFalse(reused)
            with patch.object(r.c, "load_source", side_effect=AssertionError("must not regenerate")):
                second, reused = r.process_source(root, out, entry, "contract")
            self.assertTrue(reused)
            self.assertEqual(first, second)

    def test_changed_completed_output_blocks_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            root, entry, tables, counts, contract = self.setup_case(folder)
            out = root / "output"
            with patch.object(r.c, "load_source", return_value=(tables, counts, [])):
                rec, _ = r.process_source(root, out, entry, "contract")
            path = out / r.source_relative(entry) / rec["outputs"][0]["path"]
            with path.open("ab") as stream:
                stream.write(b"changed")
            with self.assertRaisesRegex(ValueError, "resume_output_changed"):
                r.process_source(root, out, entry, "contract")

    def test_source_limit_and_same_contract_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            root, entry, tables, counts, contract = self.setup_case(folder)
            out = root / "output"
            with patch.object(r.c, "load_source", return_value=(tables, counts, [])):
                r.run(root, out, contract, max_sources=1)
            rp = out / r.source_relative(entry) / "RECEIPT.json"
            before = r.c.sha(rp)
            r.run(root, out, contract, max_sources=1)
            self.assertEqual(r.c.sha(rp), before)
            self.assertEqual(r.c.read(out / "STATE.json")["status"], "paused_at_source_limit")
            self.assertFalse((out / "FINAL.json").exists())

    def test_stop_marker_preserved_without_processing(self):
        with tempfile.TemporaryDirectory() as folder:
            root, entry, tables, counts, contract = self.setup_case(folder)
            out = root / "output"
            out.mkdir()
            (out / "STOP").write_text("intentional", encoding="utf-8")
            with patch.object(r.c, "load_source", side_effect=AssertionError("must not process")):
                r.run(root, out, contract)
            self.assertTrue((out / "STOP").exists())
            self.assertEqual(r.c.read(out / "STATE.json")["status"], "paused_by_stop_marker")

    def test_changed_contract_blocks_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            root, entry, tables, counts, contract = self.setup_case(folder)
            out = root / "output"
            with patch.object(r.c, "load_source", return_value=(tables, counts, [])):
                r.run(root, out, contract, max_sources=1)
            with self.assertRaisesRegex(ValueError, "run_contract_changed"):
                r.run(root, out, dict(contract, changed=True))

    def test_actual_competing_process_cannot_acquire_guard(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            script_dir = str(Path(r.__file__).parent)
            code = ("import sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);"
                    "from run_bareun33_common_source import exclusive;"
                    "\nwith exclusive(Path(sys.argv[2])): print('unexpected_acquisition')")
            with r.exclusive(out):
                result = subprocess.run([sys.executable, "-c", code, script_dir, str(out)],
                                        capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("unexpected_acquisition", result.stdout)


if __name__ == "__main__":
    unittest.main()
