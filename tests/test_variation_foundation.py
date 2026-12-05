import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/python'))
import variation_foundation as v

class Queries(unittest.TestCase):
    def test_duplicate_and_none_synthetic(self):
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            v.unique_prepared([{'annotation_id':'x'}, {'annotation_id':'x'}])
        self.assertEqual(v.query([{'id':'x','combination_key':None}],text='None'),[])
        with self.assertRaises(ValueError):
            v.require(False,'runs even under python -O')

    def test_candidate_screen_is_not_outcome(self):
        r={'text':'아는','a':0,'kind':'l_n','scope':'intra_eojeol','factors':{}}
        self.assertEqual(v.classify_candidate(r)['primary_status'],'hold')
        r.update(text='칼날')
        self.assertEqual(v.classify_candidate(r)['primary_status'],'pending_human_eligibility')
        self.assertNotIn('realization',v.classify_candidate(r))

    def test_support_requires_known_pair(self):
        rs=[dict(combination_key='p',speaker_key='s',corpus='seoul')]*2
        s=v.support(rs)
        self.assertEqual(s['repeated_speaker_pair_cells'],1)
        self.assertEqual(s['prosodic_overlap_status'],'unmeasured')

    @classmethod
    def setUpClass(cls):
        cls.bundle = v.load()

    def test_frozen_counts(self):
        s = v.summarize(self.bundle['records'])
        self.assertEqual((s['candidate_occurrences'], s['sources'], s['utterances'], s['exact_contact_unknown']), (808,84,780,634))
        self.assertIsNone(s['realization_rate'])

    def test_no_rows_is_not_zero_rate(self):
        s = v.summarize(v.query(self.bundle['records'], text='DOES_NOT_EXIST_123'))
        self.assertEqual(s['candidate_occurrences'], 0)
        self.assertIsNone(s['realization_rate'])

    def test_query_and_pair_identity(self):
        rows=v.query(self.bundle['records'], kind='tense', corpus='seoul')
        self.assertEqual(len(rows),16)
        self.assertTrue(all(r['subtype']=='post_obstruent_candidate' for r in rows))
        self.assertTrue(all(r['lexical_key'] is None for r in rows))

    def test_separate_morph_join(self):
        byid={r['id']:r for r in self.bundle['records']}
        for m in self.bundle['morphemes']:
            r=byid[m['annotation_id']]
            self.assertEqual((m['revision'],m['audio_sha256']),(r['revision'],r['sha']))
            self.assertLess(m['start'],m['end'])
        self.assertEqual(sum(r['combination_key'] is None for r in byid.values()),73)

    def test_sources_not_sum_over_conditions(self):
        rows=self.bundle['records'][:1]*2
        s=v.summarize(rows)
        self.assertEqual((s['candidate_occurrences'],s['sources'],s['utterances']), (2,1,1))

if __name__=='__main__': unittest.main()
