from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/python'))
from automatic_contact_protocol import locate_context,recording_time,quality_gate,cell_warnings,synthetic_denominator_ladder

class ContactProtocolTests(unittest.TestCase):
    def test_within_word_bracket_does_not_invent_point(self):
        result=locate_context('국물 먹어',0,1,[('국물',.2,1.),('먹어',1.1,2.)],2.)
        self.assertEqual(result['status'],'word_context');self.assertEqual(result['word_window'],[.2,1.])
        self.assertIsNone(result['exact_contact'])
    def test_spacing_change_and_time_conversion(self):
        result=locate_context('국 물',0,2,[('국물',.2,1.)],1.4)
        self.assertEqual(result['status'],'word_context')
        self.assertAlmostEqual(recording_time(.3,1.,100.),101.3)
    def test_repeated_local_anchor_and_outside_time_are_not_forced(self):
        result=locate_context('국물',0,1,[('국물',0,.5),('국물',.6,1.)],1.)
        self.assertEqual(result['status'],'utterance_context')
        result=locate_context('국물',0,1,[('국물',-.2,.5)],1.)
        self.assertEqual(result['status'],'utterance_context')
    def test_low_model_support_or_tied_locations_stay_unresolved(self):
        e=dict(eligibility='clear',audio_verified=True,localization_unique=True,region_in_bounds=True,
            method='independent_phone_model',support_score=.65,location_margin=.15,localization_basis='independent_phone_aligned_region')
        self.assertTrue(quality_gate(e)['primary_usable'])
        self.assertFalse(quality_gate(e,threshold=.7)['primary_usable'])
        self.assertFalse(quality_gate(dict(e,location_margin=.05))['primary_usable'])
        self.assertFalse(quality_gate(dict(e,eligibility='unknown'))['primary_usable'])
        self.assertTrue(quality_gate(dict(e,eligibility='unknown'))['expanded_usable'])
        self.assertFalse(quality_gate(dict(e,eligibility='excluded'))['expanded_usable'])
        self.assertFalse(quality_gate(dict(e,support_score=1.1))['primary_usable'])
        self.assertFalse(quality_gate(dict(e,localization_basis='word_context'))['primary_usable'])
    def test_transcription_and_model_methods_are_distinct(self):
        e=dict(eligibility='clear',audio_verified=True,localization_unique=True,region_in_bounds=True,
            method='existing_phonetic_transcription',reference_mapping_verified=True,localization_basis='source_phonetic_anchor')
        self.assertTrue(quality_gate(e)['primary_usable'])
        self.assertFalse(quality_gate(dict(e,reference_mapping_verified=False))['primary_usable'])
    def test_unknown_factor_and_outcome_never_become_nonrealization(self):
        counts=synthetic_denominator_ladder([dict(eligibility='clear',usable=True,outcome='target',is_target=True),
            dict(eligibility='clear',usable=False,outcome=None),dict(eligibility='unknown'),dict(eligibility='excluded')])
        self.assertEqual(counts,dict(candidate=4,eligible=2,eligibility_unknown=1,excluded=1,assessed=1,unresolved=1,target=1))
        self.assertIn('small_cell_n',cell_warnings(4,1,1))

if __name__=='__main__':unittest.main()
