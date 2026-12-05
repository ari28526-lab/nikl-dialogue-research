import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts/python'))
from check_exact_pcm_multi_plan import check
class MultiPCM(unittest.TestCase):
    def test_stops_when_found(self):
        seen=[]
        def reader(p,t):
            seen.append(p);return dict(status='exact_file_readable' if p=='b' else 'declared_path_not_found')
        self.assertEqual(check(dict(utterance_id='u',paths=['a','b','c']),reader)['status'],'source_file_readable')
        self.assertEqual(seen,['a','b'])
    def test_no_global_absence(self):
        r=check(dict(utterance_id='u',paths=['a']),lambda p,t:dict(status='declared_path_not_found'))
        self.assertFalse(r['source_absence_established'])
    def test_error_stops(self):
        with self.assertRaises(RuntimeError):check(dict(utterance_id='u',paths=['a','b']),lambda p,t:dict(status='exact_file_timeout'))
