import itertools
import math
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/python'))
from automatic_realization_offline import *
from automatic_realization_policy import require_execution_authorized

class OfflineTests(unittest.TestCase):
    def test_ctc_against_exhaustive_paths(self):
        frames=[[.2,.7,.1],[.6,.3,.1],[.1,.8,.1]]
        for target in ([1],[1,1],[1,2]):
            expected=0
            for path in itertools.product(range(3),repeat=3):
                collapsed=[p for i,p in enumerate(path) if (i==0 or p!=path[i-1]) and p!=0]
                if collapsed==list(target):expected+=math.prod(frames[i][p] for i,p in enumerate(path))
            actual=ctc_log_probability(frames,target,0)
            self.assertAlmostEqual(math.exp(actual),expected)
    def test_equal_priors_duplicate_variants_and_no_outcome(self):
        a=variant_support([[.1,.8,.1]],{'a':[[1],[1]],'b':[[2]]},0)
        self.assertAlmostEqual(a['scores']['a'],.8)
        self.assertIsNone(a['outcome'])
    def test_ambiguous_target_and_low_context_cannot_pass(self):
        loc=dict(support_score=.9,location_margin=.2,unique=True)
        self.assertFalse(prepared_decision_support(loc,{'a':.8,'b':.79})['usable'])
        self.assertTrue(prepared_decision_support(loc,{'a':.8,'b':.5})['usable'])
        loc['support_score']=.4
        self.assertFalse(prepared_decision_support(loc,{'a':.8,'b':.5})['usable'])
    def test_phenomenon_templates_and_insertion_context(self):
        self.assertEqual(surface_variants('tense','k','G')['tense'],[('k','GG')])
        self.assertEqual(surface_variants('obs_m','k','M')['nasal'],[('NG','M')])
        self.assertIn(('L',),surface_variants('n_l','N','L')['LL'])
        for kind in ('tense','obs_n','obs_m','obs_l','n_l','l_n','ni_i','ni_j'):
            left={'n_l':'N', 'l_n':'L','ni_i':'L','ni_j':'L'}.get(kind,'k')
            right={'tense':'G','obs_n':'N','obs_m':'M','l_n':'N'}.get(kind,'L')
            self.assertGreaterEqual(len(surface_variants(kind,left,right,['I'])),2)
        with self.assertRaises(ValueError):surface_variants('ni_i','L','I')
    def test_surface_paths_from_literature_review(self):
        self.assertIn(('R','N'), surface_variants('n_l','N','L')['surface_LN'])
        self.assertEqual(surface_variants('obs_l','k','L')['stop_N'], [('k','N')])
        for kind, tail in [('ni_i', ('I',)), ('ni_j', ('J','A'))]:
            for left in ('k','N','L','R'):
                variants = surface_variants(kind, left, '', tail)
                self.assertIn((left,'L') + tail, variants['surface_liquid'])
                single = {'L': 'unresolved_single_liquid', 'R': 'unresolved_single_liquid',
                          'N': 'unresolved_single_nasal'}.get(left, 'zero_onset')
                self.assertIn((left,) + tail, variants[single])
                paths = [path for group in variants.values() for path in group]
                self.assertEqual(len(paths), len(set(paths)))

    def test_wrong_underlying_contact_does_not_generate_other_phenomenon(self):
        for kind, left, right in [('obs_l','k','N'), ('n_l','L','N'), ('l_n','N','R')]:
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                surface_variants(kind, left, right)
        for kind, left, right in [('obs_l','k','R'), ('n_l','N','R'), ('l_n','R','N')]:
            self.assertIn('baseline', surface_variants(kind, left, right))

    def test_inserted_and_resyllabified_stop_paths(self):
        for kind, tail in [('ni_i', ('I',)), ('ni_j', ('J','A'))]:
            for left, nasal, onset in [('p','M','B'), ('t','N','D'), ('k','NG','G')]:
                classes = surface_variants(kind, left, '', tail, resyllabified_onset=onset)
                self.assertIn((nasal, 'N') + tail, classes['direct_N'])
                self.assertIn((left,) + tail, classes['zero_onset'])
                self.assertIn((onset,) + tail, classes['zero_onset'])
                self.assertNotIn((onset,) + tail, surface_variants(kind,left,'',tail)['zero_onset'])
        with self.assertRaises(ValueError):
            surface_variants('ni_j', 'k', '', ('J','A'), resyllabified_onset='B')

    def test_merged_nasal_and_liquid_evidence_cannot_yield_assessed_results(self):
        location = dict(unique=True, support_score=1.0, location_margin=1.0)
        cases = [('obs_n','t','N',(),('N',)), ('obs_m','p','M',(),('M',)),
                 ('obs_l','t','L',(),('N',)), ('ni_i','N','',('I',),('N','I')),
                 ('ni_i','t','',('I',),('N','I')), ('ni_j','L','',('J','A'),('L','J','A'))]
        for kind, tail in [('ni_i', ('I',)), ('ni_j', ('J','A'))]:
            for left, observed in itertools.product(('L','R'), repeat=2):
                cases.append((kind, left, '', tail, (observed,) + tail))
        for kind, left, right, tail, observed in cases:
            classes = surface_variants(kind, left, right, tail)
            phones = sorted({p for variants in classes.values() for variant in variants for p in variant})
            ids = {p: i + 1 for i, p in enumerate(phones)}
            encoded = {c: [[ids[p] for p in v] for v in variants] for c, variants in classes.items()}
            frames = [[float(i == ids[p]) for i in range(len(ids) + 1)] for p in observed]
            scores = variant_support(frames, encoded, blank=0)['scores']
            decision = prepared_decision_support(location, scores)
            self.assertTrue(decision['top_surface_path'].startswith('unresolved_'))
            self.assertFalse(decision['usable'])
            self.assertIsNone(decision['synthetic_candidate'])

    def test_invalid_frames_and_impossible_repeated_phone(self):
        with self.assertRaises(ValueError):ctc_log_probability([[1.1,-.1]],[1],0)
        self.assertEqual(ctc_log_probability([[.1,.9]],[1,1],0),-math.inf)
    def test_anchor_tie_singleton_and_two_sides(self):
        a=dict(region=[0,1],outside_anchor_support=[.9,.9])
        b=dict(region=[1,2],outside_anchor_support=[.9,.9])
        self.assertFalse(anchor_location([a,b])['unique'])
        self.assertFalse(anchor_location([a])['unique'])
        b['outside_anchor_support']=[.4,.4]
        self.assertAlmostEqual(anchor_location([a,b])['location_margin'],.5)
    def test_exceptions_unknown_and_merged(self):
        self.assertIn('noise_unchecked',exception_reasons({}))
        clean={k:False for k in ('silence','overlap','noise','truncated','channel_problem')}
        self.assertEqual(exception_reasons(clean),[])
        self.assertIn('region_only_no_forced_point',exception_reasons(dict(clean,merged_segment=True)))
        self.assertIn('recovery_unverified',exception_reasons(dict(clean,recovered_audio=True)))
    def test_bounds_missing_not_zero(self):
        b=synthetic_missingness_bounds(10,8,4,2)
        self.assertEqual((b['eligible_lower'],b['eligible_upper']),(.25,.75))
        self.assertIsNone(synthetic_missingness_bounds(0,0,0,0)['assessed_rate'])
    def test_coverage_names_distinguish_candidate_and_eligible_denominators(self):
        result = synthetic_missingness_bounds(100, 80, 60, 30)
        self.assertEqual(result['assessed_per_candidate'], .6)
        self.assertEqual(result['assessed_per_eligible'], .75)
        self.assertEqual(result['coverage'], result['assessed_per_candidate'])
        unassessable = synthetic_missingness_bounds(10, 0, 0, 0)
        self.assertEqual(unassessable['assessed_per_candidate'], 0)
        self.assertIsNone(unassessable['assessed_per_eligible'])

    def test_restart_rollback_failure_isolation_and_human_protection(self):
        test_root=Path(__file__).resolve().parents[1]/'work/automatic_realization_preparation_20261110/synthetic_tests'
        test_root.mkdir(parents=True,exist_ok=True)
        assert test_root.resolve().is_relative_to(Path(__file__).resolve().parents[1])
        with tempfile.TemporaryDirectory(dir=test_root) as d:
            path=Path(d)/'test.sqlite';s=PreparedStore(path);other=PreparedStore(path)
            self.assertTrue(s.claim('a'));self.assertFalse(other.claim('a'))
            with self.assertRaises(RuntimeError):other.complete('a',{})
            s.human('a',{'judgment':'synthetic_human'})
            with self.assertRaises(RuntimeError):s.complete('a',{'x':1},simulate_failure=True)
            self.assertEqual(s.db.execute('SELECT result FROM jobs').fetchone()[0],None)
            other.close();s.close();s=PreparedStore(path)
            with self.assertRaises(RuntimeError):s.recover('a')
            s.recover('a',True);s.complete('a',{'x':2})
            self.assertFalse(s.claim('a'))
            s.claim('bad');s.fail('bad','synthetic_error');s.claim('good');s.complete('good',{})
            self.assertEqual(s.db.execute('SELECT count(*) FROM human_events').fetchone()[0],1)
            with self.assertRaises(sqlite3.IntegrityError):s.db.execute('UPDATE human_events SET payload=?',('{}',))
            s.db.rollback();s.close()
    def test_cache_changes_with_rules_and_clock(self):
        args=['i','a','m','r',{'offset':0},'env']
        k=cache_key(*args);args[4]={'offset':1};self.assertNotEqual(k,cache_key(*args))
        args[4]={'offset':0};args[3]='r2';self.assertNotEqual(k,cache_key(*args))
    def test_disk_floor(self):
        with patch('automatic_realization_offline.shutil.disk_usage',return_value=type('D',(),{'free':9})()):
            with self.assertRaises(RuntimeError):check_space('.',10)
    def test_actual_execution_still_blocked(self):
        with self.assertRaises(RuntimeError):require_execution_authorized()
        from automatic_realization_model_adapter import infer_verified_clip
        with self.assertRaises(RuntimeError):infer_verified_clip('nonexistent.wav','none','none')

if __name__=='__main__':unittest.main()
