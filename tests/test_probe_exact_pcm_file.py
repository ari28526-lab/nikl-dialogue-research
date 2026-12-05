import importlib.util,tempfile,unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location('probe',Path(__file__).parents[1]/'scripts/python/probe_exact_pcm_file.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class ExactPCM(unittest.TestCase):
    def test_small(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'x.pcm';p.write_bytes(b'abc')
            self.assertEqual(m.probe(p)['bytes'],3)
            self.assertTrue(m.probe(p)['full_file_hashed'])
    def test_large_prefix(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'x.pcm';p.write_bytes(b'a'*70000)
            self.assertEqual(m.probe(p)['prefix_bytes'],65536)
            self.assertFalse(m.probe(p)['full_file_hashed'])
    def test_missing_is_not_global_absence(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(m.probe(Path(d)/'missing.pcm')['source_absence_established'])
