import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts/python'))
from collect_pcm_presence import merge
class Presence(unittest.TestCase):
    def test_found_overrides_candidate_miss(self):
        rows=merge([dict(utterance_id='a')],[[dict(utterance_id='a',path='x',result=dict(status='exact_file_readable',bytes=2))]])
        self.assertEqual(rows[0]['source_pcm_presence'],'directly_readable')
        self.assertFalse(rows[0]['source_pcm_absence_established'])
    def test_missing_not_global_absence(self):
        rows=merge([dict(utterance_id='a')],[[dict(utterance_id='a',result=dict(status='declared_path_not_found'))]])
        self.assertFalse(rows[0]['source_pcm_absence_established'])
    def test_unknown_id(self):
        with self.assertRaises(ValueError):merge([],[[dict(utterance_id='a')]])
