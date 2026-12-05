import copy,sys,tempfile,unittest,sqlite3
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/python'))
from bareun33_candidate_queue import Queue

class QueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]/'work')
        self.path=Path(self.tmp.name)/'q.sqlite';self.q=Queue(self.path,{'parent':'synthetic'})
        self.targets=[dict(target_id=str(i),lemma=str(i),pos='NNG',priority='primary' if i<3 else 'dialect_later') for i in range(4)]
        self.jobs=[dict(id=str(i),sha='parent',eo=10,chars=40,target_ids=[str(i)],primary_targets=int(i<3)) for i in range(4)]
        self.history={'0':'response_verified','1':'uncertain_no_retry'}
    def tearDown(self):self.q.close();self.tmp.cleanup()
    def ingest(self):return self.q.ingest('source','sha',self.jobs,self.targets,lambda l,p:10-int(l),8,self.history)
    def final(self):return self.q.finalize(dict(sources=1,jobs=4,eo=40,targets=4,primary=3,high=3))
    def test_order_and_prefix_excludes_history(self):
        self.ingest();self.final()
        self.assertEqual([j['id'] for j in self.q.ordered()],['0','1','2','3'])
        self.assertEqual(self.q.prefix(19),dict(contexts=1,eo=10,targets=1,primary=1,high=1,dialect=0))
    def test_resume_preserves_and_changed_source_rejected(self):
        self.assertTrue(self.ingest());self.q.close();self.q=Queue(self.path,{'parent':'synthetic'})
        self.assertFalse(self.ingest());self.jobs[0]['eo']=11
        with self.assertRaisesRegex(ValueError,'resumed_source_changed'):self.ingest()
    def test_partial_and_wrong_accounting_rejected(self):
        self.ingest()
        with self.assertRaisesRegex(ValueError,'incomplete_queue'):list(self.q.ordered())
        with self.assertRaisesRegex(ValueError,'accounting'):self.q.finalize({})
        self.final()
    def test_duplicate_context_rolls_back_source(self):
        self.ingest()
        with self.assertRaises(sqlite3.IntegrityError):
            self.q.ingest('other','sha',self.jobs,self.targets,lambda l,p:10-int(l),8,self.history)
        self.assertEqual(self.q.db.execute('SELECT count(*) FROM sources').fetchone()[0],1)
    def test_mixed_context_keeps_dialect_and_no_mutation(self):
        self.jobs[0]['target_ids'].append('3');self.jobs.pop()
        before=copy.deepcopy(self.jobs);self.ingest()
        self.q.finalize(dict(sources=1,jobs=3,eo=30,targets=4,primary=3,high=3))
        self.assertEqual(list(self.q.ordered())[0]['targets'],2);self.assertEqual(before,self.jobs)
    def test_unknown_history_or_frequency_rejected(self):
        self.history['0']='intent'
        with self.assertRaisesRegex(ValueError,'history_state'):self.ingest()
        self.history={}
        with self.assertRaisesRegex(ValueError,'frequency_missing'):
            self.q.ingest('source','sha',self.jobs,self.targets,lambda l,p:0,8,self.history)
    def test_contract_change_rejected(self):
        with self.assertRaisesRegex(ValueError,'contract_changed'):Queue(self.path,{'parent':'changed'})

if __name__=='__main__':unittest.main()
