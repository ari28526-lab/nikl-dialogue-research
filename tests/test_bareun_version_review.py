import copy
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('review', Path(__file__).resolve().parents[1] / 'scripts/python/build_bareun_version_review.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.base = {'schema': 'x', 'source_sha256': 'abc', 'cases': [{'id': 'c', 'evidence': {'source': 'id'}, 'review': {'decision': 'pending', 'confirmed': False, 'proposal': '', 'reason': '', 'evidence_refs': '', 'reviewer': '', 'reviewed_at': ''}}]}
    def test_draft_does_not_apply(self):
        self.assertEqual(m.validate(self.base, self.base)['proposals'], [])
    def test_changed_evidence_rejected(self):
        d = copy.deepcopy(self.base); d['cases'][0]['evidence']['source'] = 'other'
        with self.assertRaises(ValueError): m.validate(d, self.base)
    def test_unjustified_confirmation_rejected(self):
        d = copy.deepcopy(self.base); d['cases'][0]['review'].update(decision='custom', confirmed=True)
        with self.assertRaises(ValueError): m.validate(d, self.base)
    def test_approved_proposal_remains_proposal(self):
        d = copy.deepcopy(self.base); d['cases'][0]['review'].update(decision='custom', confirmed=True, proposal='수정', reason='문맥', evidence_refs='녹음', reviewer='연구자', reviewed_at='2026-10-07')
        result = m.validate(d, self.base)
        self.assertEqual(len(result['proposals']), 1)
        self.assertFalse(result['corpus_modified'])
    def test_duplicate_rejected(self):
        d = copy.deepcopy(self.base); d['cases'].append(copy.deepcopy(d['cases'][0]))
        with self.assertRaises(ValueError): m.validate(d, self.base)
    def test_proposal_preserves_group_target_evidence(self):
        base = copy.deepcopy(self.base)
        base['cases'][0]['evidence']['saved_group_evidence'] = {'morph': '화', 'pos': 'NNG', 'bareun_group': '1', 'dictionary_group': '2'}
        d = copy.deepcopy(base)
        d['cases'][0]['review'].update(decision='prefer_previous', confirmed=True, reason='문맥 확인', evidence_refs='녹음', reviewer='연구자', reviewed_at='2026-10-07')
        proposal = m.validate(d, base)['proposals'][0]
        self.assertEqual(proposal['evidence']['saved_group_evidence']['morph'], '화')
