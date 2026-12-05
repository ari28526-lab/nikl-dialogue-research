import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/python'))
import run_bareun33_frequency as r
from test_bareun33_resumable_audit import setup_case
from test_bareun33_common_source import fixture


def frequency_fixture(corpus):
    base,supp,docs=fixture(corpus)
    if corpus=='seoul':
        base['morphology'][0]['token_text']='연구'
        supp['results'][0]['bareun']['token_text']='연구'
        docs['utterances'][0]['analysis']['morphemes'][0]['token_text']='연구'
    else:
        base['morphemes'][0].update(token_surface='연구',token_begin_utf32=0)
        u=docs[0]['utterances'][0]
        u['analysis']['morphemes'][0].update(token_surface='연구',token_begin_utf32=0)
        u['analysis']['input_and_response']={'form':'연구','response_begin_utf32':10}
    return base,supp,docs


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        with patch('test_bareun33_resumable_audit.fixture',side_effect=frequency_fixture):
            self.common,pc=setup_case(self.root)
        with patch.object(r.c,'gate',return_value=({},pc['sources'])):
            audit=r.b1.audit(self.common,self.root,pc)
        r.save_retry(self.common/'AUDIT.json',audit)
        self.contract=r.build_contract(self.common);self.contract['minimum_free_gib']=0
        self.out=self.root/'frequency'

    def execute(self,**kw):return r.execute(self.common,self.out,self.contract,**kw)

    def test_storage_resume_then_full_independent_audit_and_exports(self):
        self.assertIsNone(self.execute(max_new_sources=1))
        before=list((self.out/'sources').glob('*/*/RECEIPT.json'))[0]
        digest=r.c.sha(before)
        with patch.object(r,'compute',wraps=r.compute) as calc:
            result=self.execute()
        # One remaining storage source plus two independently audited sources.
        self.assertEqual(calc.call_count,3)
        self.assertEqual(result['status'],'passed_B2_frequency')
        self.assertEqual(r.c.sha(before),digest)
        self.assertEqual(len(result['exports']),14)
        self.assertEqual(result['counts']['modu']['morphemes'],1)

    def test_transaction_crash_does_not_double_count(self):
        self.out.mkdir();path=self.out/'db.sqlite';db=r.database(path,'test');db.close()
        script="""
import sys,os
from pathlib import Path
sys.path.insert(0,sys.argv[1]);import run_bareun33_frequency as r
d=r.database(Path(sys.argv[2]),'test')
row=dict(unit='morpheme',mode='collapsed',base_key='x',semantic_key='',quality='q',frequency=7)
r.ingest(d,'source','sha','seoul',[row],after_insert=lambda:os._exit(42))
"""
        p=subprocess.run([sys.executable,'-c',script,str(Path(r.__file__).parent),str(path)],capture_output=True)
        self.assertEqual(p.returncode,42,p.stderr)
        db=r.database(path,'test')
        self.addCleanup(db.close)
        self.assertEqual(db.execute('SELECT COUNT(*) FROM frequencies').fetchone()[0],0)
        row=dict(unit='morpheme',mode='collapsed',base_key='x',semantic_key='',quality='q',frequency=7)
        r.ingest(db,'source','sha','seoul',[row]);r.ingest(db,'source','sha','seoul',[row])
        self.assertEqual(db.execute('SELECT SUM(frequency) FROM frequencies').fetchone()[0],7)

    def test_independent_audit_resume_reuses_completed_source(self):
        with patch.object(r,'independent_audit',return_value=None):self.execute()
        self.assertIsNone(r.independent_audit(self.common,self.out,self.contract,max_new_sources=1))
        with patch.object(r,'compute',wraps=r.compute) as calc:
            result=r.independent_audit(self.common,self.out,self.contract)
        self.assertEqual(calc.call_count,1);self.assertEqual(result['audit_sources_reused'],1)

    def test_modified_completed_output_rejected(self):
        self.execute(max_new_sources=1)
        rp=next((self.out/'sources').glob('*/*/RECEIPT.json'));rec=r.c.read(rp)
        with (rp.parent/rec['outputs'][0]['path']).open('ab') as f:f.write(b'bad')
        with self.assertRaisesRegex(ValueError,'B2_output_changed'):self.execute()

    def test_changed_contract_rejected(self):
        self.execute(max_new_sources=1);self.contract['policy']='changed'
        with self.assertRaisesRegex(ValueError,'B2_contract_changed'):self.execute()

    def test_changed_input_rejected_on_storage_resume(self):
        self.execute(max_new_sources=1)
        entry=self.contract['sources'][0];rp=self.common/r.b1.source_relative(entry)/'RECEIPT.json'
        rec=r.c.read(rp);item=next(x for x in rec['outputs'] if x['path'].endswith('contexts.parquet'))
        with (rp.parent/item['path']).open('ab') as f:f.write(b'bad')
        with self.assertRaisesRegex(ValueError,'B2_input_changed'):self.execute()

    def test_stop_preserved_then_resume(self):
        self.execute(max_new_sources=1);(self.out/'STOP').write_text('stop')
        self.assertIsNone(self.execute());self.assertTrue((self.out/'STOP').exists())
        (self.out/'STOP').unlink();self.assertEqual(self.execute()['status'],'passed_B2_frequency')

    def test_independent_aggregate_detects_corruption(self):
        with patch.object(r,'independent_audit',return_value=None):self.execute()
        db=sqlite3.connect(self.out/'frequencies.sqlite');db.execute('UPDATE frequencies SET frequency=frequency+1');db.commit();db.close()
        f=r.c.read(self.out/'FINAL.json');f['database_sha256']=r.c.sha(self.out/'frequencies.sqlite');r.save_retry(self.out/'FINAL.json',f)
        with self.assertRaisesRegex(ValueError,'B2_global_aggregation'):r.independent_audit(self.common,self.out,self.contract)
        self.assertFalse((self.out/'AUDIT.json').exists())

    def test_duplicate_parent_cohort_rejected(self):
        f=r.c.read(self.common/'FINAL.json');f['receipts'][1]=f['receipts'][0];r.save_retry(self.common/'FINAL.json',f)
        a=r.c.read(self.common/'AUDIT.json');a['checked_receipts']=f['receipts'];a['final_sha256']=r.c.sha(self.common/'FINAL.json');r.save_retry(self.common/'AUDIT.json',a)
        with self.assertRaisesRegex(ValueError,'B2_parent_cohort'):r.build_contract(self.common)

    def test_failed_export_preserves_audit_source_transactions(self):
        with patch.object(r,'export_all',side_effect=PermissionError('locked')):
            with self.assertRaises(PermissionError):self.execute()
        with patch.object(r,'compute',side_effect=AssertionError('no source recompute')):
            result=self.execute()
        self.assertEqual(result['audit_sources_reused'],2)

    def test_competing_runner_rejected(self):
        self.execute(max_new_sources=1)
        code="import sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);import run_bareun33_frequency as r;o=Path(sys.argv[3]);r.execute(Path(sys.argv[2]),o,r.c.read(o/'CONTRACT.json'))"
        with r.b1.exclusive(self.out):
            p=subprocess.run([sys.executable,'-c',code,str(Path(r.__file__).parent),str(self.common),str(self.out)],capture_output=True)
        self.assertNotEqual(p.returncode,0)

    def test_completed_pass_is_not_repeated(self):
        self.execute();before=r.c.sha(self.out/'AUDIT.json')
        with patch.object(r,'storage',side_effect=AssertionError('no repeat')):
            self.assertEqual(self.execute()['status'],'passed_B2_frequency')
        self.assertEqual(before,r.c.sha(self.out/'AUDIT.json'))


if __name__=='__main__':unittest.main()
