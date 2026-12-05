import gzip
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/python'))
from prosody_review_preparation import cue_sharing,contour_prepared

class ReviewCriteriaTests(unittest.TestCase):
    def test_missing_cues_do_not_imply_independence(self):
        self.assertFalse(cue_sharing(None,None)['independent_comparison_ready'])
        self.assertFalse(cue_sharing([],[],outcome_used_for_boundary=False,independence_reviewed=True)['independent_comparison_ready'])
    def test_shared_f0_requires_sensitivity(self):
        a=cue_sharing(['F0','pause'],['F0','VOT'],outcome_used_for_boundary=False,independence_reviewed=True)
        self.assertEqual(a['shared_cues'],['F0']);self.assertFalse(a['independent_comparison_ready'])
        a=cue_sharing(['raw_F0'],['corrected_F0'],outcome_used_for_boundary=False,independence_reviewed=True)
        self.assertEqual(a['shared_cues'],['F0'])
    def test_unknown_cue_names_do_not_pass(self):
        a=cue_sharing(['unknown_name'],['closure'],outcome_used_for_boundary=False,independence_reviewed=True)
        self.assertFalse(a['independent_comparison_ready'])
    def test_outcome_must_not_define_boundary(self):
        self.assertEqual(cue_sharing(['pause'],['closure'],outcome_used_for_boundary=True)['status'],'outcome_fed_into_boundary')
        self.assertFalse(cue_sharing(['segmental_label'],['closure'],outcome_used_for_boundary=False,independence_reviewed=True)['independent_comparison_ready'])
    def test_syntax_and_alignment_proxy_are_not_observed_boundary(self):
        self.assertFalse(cue_sharing(['syntax','aligned_gap'],['closure'],outcome_used_for_boundary=False,independence_reviewed=True)['independent_comparison_ready'])
    def test_distinct_cues_still_require_review(self):
        args=dict(outcome_used_for_boundary=False)
        self.assertFalse(cue_sharing(['pause'],['closure'],**args)['independent_comparison_ready'])
        self.assertTrue(cue_sharing(['pause'],['closure'],independence_reviewed=True,**args)['independent_comparison_ready'])
    def test_contact_f0_is_not_full_ap_contour(self):
        a=dict(scope='contact_bilateral',AP_region_verified=True,quality_reviewed=True,
               syllable_count_source='realized_audio',normalization_rule_verified=True)
        self.assertFalse(contour_prepared(**a));a['scope']='whole_AP';self.assertTrue(contour_prepared(**a))
        a['AP_region_verified']=None;self.assertFalse(contour_prepared(**a))
    def test_sidecar_keeps_labels_and_unmeasured_values_empty(self):
        root=Path(__file__).resolve().parents[1]
        with gzip.open(root/'outputs/reviews/prosody_review_criteria_20261110/운율검토_부가준비장부.jsonl.gz','rt',encoding='utf-8') as f:rows=[json.loads(s) for s in f]
        self.assertEqual(len(rows),808)
        for r in rows:
            self.assertIsNone(r['boundary_observed']['label']);self.assertIsNone(r['tone_observed']['category'])
            self.assertIsNone(r['segmental_observed']['automatic']);self.assertIsNone(r['contact_point'])
            self.assertTrue(all(v is None for v in r['AP_context'].values()))
            self.assertTrue(all(v is None for v in r['F0'].values()))
            self.assertFalse(r['entry_enabled'])

if __name__=='__main__':unittest.main()
