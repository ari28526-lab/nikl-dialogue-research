import importlib.util,unittest
from pathlib import Path
s=importlib.util.spec_from_file_location('audit',Path(__file__).parents[1]/'scripts/python/audit_unresolved_audio_context.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Tests(unittest.TestCase):
 def data(self):return dict(discourse_id='doc',utterances=[dict(utterance_id='a',turn_order=1,original=dict(form='',note='review'),analysis=dict(status='empty_source_not_analyzed')),dict(utterance_id='b',turn_order=2,original=dict(form='present',note=''),analysis=dict(status='response_saved'))])
 def test_partial_preserves_uncertainty(self):
  r=m.audit_document(self.data(),{'a'});self.assertEqual(r['empty_text'],1);self.assertFalse(r['entire_discourse_unresolved']);self.assertFalse(r['global_source_absence_established'])
 def test_full_and_bad_id(self):
  self.assertTrue(m.audit_document(self.data(),{'a','b'})['entire_discourse_unresolved'])
  with self.assertRaises(ValueError):m.audit_document(self.data(),{'unknown'})
if __name__=='__main__':unittest.main()
