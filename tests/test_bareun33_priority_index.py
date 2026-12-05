import copy
from pathlib import Path
import random
import sqlite3
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts/python'))
from bareun33_priority_index import PriorityIndex
from bareun33_residual_priority import rank_jobs


class IndexTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]/'work')
        self.path = Path(self.tmp.name)/'index.sqlite'
        self.idx = PriorityIndex(self.path, {'parent': 'synthetic'})
        self.targets = [dict(target_id=str(i), lemma='common' if i < 8 else 'rare',
                             pos='NNG', priority='primary') for i in range(10)]
        self.jobs = [dict(request_id=str(i), target_ids=[str(i)], text='fixture') for i in range(10)]
        self.status = {str(i): 'hold' for i in range(10)}
        self.status['2'] = 'fresh_local_context_conflict_hold'

    def tearDown(self):
        self.idx.close()
        self.tmp.cleanup()

    def ingest(self):
        return self.idx.ingest('a', 'source-sha', self.jobs, self.targets, self.status)

    def test_reference_equivalence_no_mutation(self):
        before = copy.deepcopy((self.jobs, self.targets, self.status))
        self.ingest()
        summary = self.idx.finalize(1,10,10)
        expected = rank_jobs(self.jobs,self.targets,self.status)
        self.assertEqual(list(self.idx.ordered()), expected.pop('order'))
        self.assertEqual(summary, expected)
        self.assertEqual(before, (self.jobs,self.targets,self.status))

    def test_resume_and_changed_source(self):
        self.assertTrue(self.ingest())
        self.idx.close()
        self.idx = PriorityIndex(self.path, {'parent': 'synthetic'})
        self.assertFalse(self.ingest())
        self.jobs[0]['text'] = 'changed'
        with self.assertRaisesRegex(ValueError,'source_changed'): self.ingest()

    def test_duplicate_cross_source_rolls_back(self):
        self.ingest()
        with self.assertRaises(sqlite3.IntegrityError):
            self.idx.ingest('b','different-sha',self.jobs,self.targets,self.status)
        self.assertEqual(self.idx.db.execute('SELECT count(*) FROM sources').fetchone()[0],1)
        self.idx.finalize(1,10,10)

    def test_counts_and_partial_index_rejected(self):
        self.ingest()
        with self.assertRaisesRegex(ValueError,'incomplete_index'): list(self.idx.ordered())
        with self.assertRaisesRegex(ValueError,'full_scope'): self.idx.finalize(2,10,10)
        self.idx.finalize(1,10,10)
        with self.assertRaisesRegex(ValueError,'index_already_final'):
            self.idx.ingest('b','sha',[],[],{})

    def test_contract_and_bound_and_missing_status(self):
        with self.assertRaisesRegex(ValueError,'contract_or_code'):
            PriorityIndex(self.path, {'parent':'changed'})
        with self.assertRaisesRegex(ValueError,'bound'):
            self.idx.ingest('a','sha',self.jobs,self.targets,self.status,max_records=1)
        del self.status['1']
        with self.assertRaisesRegex(ValueError,'ownership'): self.ingest()

    def test_ties_dialect_and_mixed_context(self):
        self.targets[2]['priority']='dialect_later'
        self.jobs[0]['target_ids'].append('2');self.jobs.pop(2)
        self.ingest();self.idx.finalize(1,9,10)
        self.assertEqual(list(self.idx.ordered()),rank_jobs(self.jobs,self.targets,self.status)['order'])

    def test_randomized_streamed_source_equivalence(self):
        rng=random.Random(1807)
        jobs=[];targets=[];statuses={}
        for source in range(20):
            st=[];sj=[];ss={}
            for index in range(25):
                tid=f'{source}_{index}'
                st.append(dict(target_id=tid,lemma=f'l{rng.randrange(25)}',pos=rng.choice(['NNG','VV']),
                               priority=rng.choice(['primary','primary','dialect_later'])))
                ss[tid]=rng.choice(['hold','fresh_local_machine_disagreement_hold'])
                if index%3==0: sj.append(dict(request_id=tid,target_ids=[]))
                sj[-1]['target_ids'].append(tid)
            self.idx.ingest(str(source),'sha',sj,st,ss)
            jobs.extend(sj);targets.extend(st);statuses.update(ss)
        self.idx.finalize(20,len(jobs),len(targets))
        self.assertEqual(list(self.idx.ordered()),rank_jobs(jobs,targets,statuses)['order'])


if __name__=='__main__': unittest.main()
