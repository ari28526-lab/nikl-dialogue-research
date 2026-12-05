import copy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/python'))
import bareun33_residual_priority as p

class Priority(unittest.TestCase):
    def setUp(self):
        self.targets=[dict(target_id=str(i),lemma='common' if i<8 else 'rare',pos='NNG',priority='primary') for i in range(10)]
        self.jobs=[dict(request_id=str(i),target_ids=[str(i)],text='unchanged') for i in range(10)]
        self.status={str(i):'candidate_evidence_only_context_hold' for i in range(10)}
        self.status['2']='fresh_local_context_conflict_hold'
    def test_conflict_then_common_then_rare_and_no_mutation(self):
        before=copy.deepcopy((self.jobs,self.targets,self.status))
        out=p.rank_jobs(self.jobs,self.targets,self.status)
        self.assertEqual(out['order'][0]['request_id'],'2')
        self.assertEqual([x['tier'] for x in out['order']],[0]+[1]*7+[2]*2)
        self.assertEqual(before,(self.jobs,self.targets,self.status))
    def test_ties_kept(self):
        self.assertEqual(p.frequency_band({'a':4,'b':3,'c':3}),{'a','b','c'})
    def test_dialect_later(self):
        self.targets[2]['priority']='dialect_later'
        self.assertEqual(p.rank_jobs(self.jobs,self.targets,self.status)['order'][-1]['request_id'],'2')
    def test_duplicate_owner_rejected(self):
        self.jobs[1]['target_ids']=['0']
        with self.assertRaisesRegex(ValueError,'ownership'):p.rank_jobs(self.jobs,self.targets,self.status)
    def test_missing_status_rejected(self):
        del self.status['1']
        with self.assertRaisesRegex(ValueError,'missing_status'):p.rank_jobs(self.jobs,self.targets,self.status)
    def test_mixed_context_all_targets_retained(self):
        self.jobs[0]['target_ids']+=self.jobs[2]['target_ids'];self.jobs.pop(2)
        out=p.rank_jobs(self.jobs,self.targets,self.status)
        self.assertEqual(out['order'][0]['request_id'],'0');self.assertEqual(out['target_count'],10)

if __name__=='__main__':unittest.main()
