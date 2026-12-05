import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location('copula',Path(__file__).parents[1]/'scripts/python/extract_coda_copula_candidates.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def rows(noun='때문',surface='때문이었어',ending='었',pos='NNB'):
    return [dict(utt_id='synthetic',token_index='0',morph_index=str(i),morph=x,pos=p,token_text=surface,token_begin_in_utterance='0') for i,(x,p) in enumerate([(noun,pos),('이','VCP'),(ending,'EP'),('어','EF')])]

class TestCandidates(unittest.TestCase):
    def test_full(self):
        r=m.detect(rows());self.assertEqual(len(r),1);self.assertEqual(r[0]['orthographic_class'],'full_ieot_spelling')
        self.assertFalse(r[0]['human_verified'])
    def test_resyllabified(self):
        self.assertEqual(m.resyllabified('때문','였'),'때무녔')
        self.assertEqual(m.detect(rows(surface='때무녔어'))[0]['orthographic_class'],'resyllabified_yeo_spelling_candidate')
    def test_simple_yeot(self):
        self.assertEqual(m.detect(rows(surface='때문였어'))[0]['orthographic_class'],'contracted_yeo_spelling_candidate')
    def test_vowel_noun_excluded(self):self.assertEqual(m.detect(rows(noun='친구',surface='친구였어',pos='NNG')),[])
    def test_consonant_ending_excluded(self):self.assertEqual(m.detect(rows(ending='겠')),[])
    def test_verb_and_negative_copula_excluded(self):
        r=rows();r[1]['pos']='VCN';self.assertEqual(m.detect(r),[])
        self.assertEqual(m.detect(rows(pos='VV')),[])
    def test_proper_and_cross_token_separate(self):
        r=rows(pos='NNP');r[0]['token_index']='8'
        v=m.detect(r)[0];self.assertFalse(v['same_token']);self.assertEqual(v['nominal_scope'],'proper_noun')
    def test_ng_not_generated(self):self.assertIsNone(m.resyllabified('방','였'))

if __name__=='__main__':unittest.main()
