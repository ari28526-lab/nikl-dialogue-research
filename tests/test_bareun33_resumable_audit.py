import copy
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/python'))
import bareun33_resumable_audit as a
from test_bareun33_common_source import fixture


def setup_case(root):
    root = Path(root)
    out = root / 'output'
    entries = [dict(corpus=corp, source_file='synthetic', baseline_relative=corp+'/base',
                    supplement_relative=corp+'/supplement') for corp in ('seoul', 'modu')]
    contract = dict(sources=entries, parents={}, code_sha256=a.runner.code_hashes(), minimum_free_gib=0)
    receipts, totals = [], {}
    for entry in entries:
        corp = entry['corpus']
        base, supp, doc = fixture(corp)
        inputs = []
        for rel, data in [(entry['baseline_relative']+'/analysis.json.gz', base),
                          (entry['supplement_relative']+('/supplement.json.gz' if corp=='seoul'
                                                        else '/SUPPLEMENT.json.gz'), supp)]:
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            with gzip.open(p, 'wt', encoding='utf-8') as f:
                json.dump(data, f)
            inputs.append(dict(path=rel, sha256=a.c.sha(p)))
        tables, counts = a.c.adapt(corp, 'synthetic', base, supp, doc, entry['supplement_relative'])
        with patch.object(a.c, 'load_source', return_value=(tables, counts, inputs)):
            rec, _ = a.runner.process_source(root, out, entry, a.c.digest(contract))
        a.runner.add_counts(totals, corp, rec['counts'])
        rp = a.runner.source_relative(entry)/'RECEIPT.json'
        receipts.append(dict(relative=rp.as_posix(), sha256=a.c.sha(out/rp)))
    a.save_retry(out/'CONTRACT.json', contract)
    a.save_retry(out/'FINAL.json', dict(contract_sha256=a.c.digest(contract), receipts=receipts, counts=totals))
    return out, contract


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.out, self.contract = setup_case(self.root)
        self.cache = self.out/'_audit_resume_v2'

    def run_audit(self, **kw):
        return a.audit(self.out, self.root, self.contract,
                       gate=lambda: ({}, self.contract['sources']), **kw)

    def pause(self):
        return self.run_audit(max_new_sources=1)

    def test_actual_process_exit_then_only_remaining_rows_checked(self):
        script = """
import sys,os
from pathlib import Path
sys.path[:0]=sys.argv[1:3]
import bareun33_resumable_audit as a
root=Path(sys.argv[3]);out=root/'output';c=a.c.read(out/'CONTRACT.json')
calls=0
def check(root,rp,rec):
 global calls
 calls+=1
 if calls==2: os._exit(42)
 a.validate_source(root,rp,rec)
a.audit(out,root,c,gate=lambda:({},c['sources']),validator=check)
"""
        result = subprocess.run([sys.executable, '-c', script, str(Path(a.__file__).parent),
                                 str(Path(__file__).parent), str(self.root)], capture_output=True)
        self.assertEqual(result.returncode, 42, result.stderr)
        self.assertEqual(len(list(self.cache.glob('source-*.json'))), 1)
        with patch.object(a, 'validate_source', wraps=a.validate_source) as checked:
            result = self.run_audit()
        self.assertEqual(checked.call_count, 1)
        self.assertEqual((result['new_sources'], result['reused_sources']), (1, 1))
        self.assertEqual(result['counts']['seoul']['morphemes'], 1)
        self.assertFalse((self.out/'AUDIT.json').exists())

    def test_changed_input_rejected_even_with_checkpoint(self):
        self.pause()
        p=self.root/self.contract['sources'][0]['baseline_relative']/'analysis.json.gz'
        with p.open('ab') as f: f.write(b'changed')
        with self.assertRaisesRegex(ValueError,'audit_input_changed'): self.run_audit()

    def test_changed_output_rejected_even_with_checkpoint(self):
        self.pause()
        rp=self.out/a.runner.source_relative(self.contract['sources'][0])/'RECEIPT.json'
        p=rp.parent/a.c.read(rp)['outputs'][0]['path']
        with p.open('ab') as f: f.write(b'changed')
        with self.assertRaisesRegex(ValueError,'audit_artifact_changed'): self.run_audit()

    def test_corrupt_checkpoint_rejected(self):
        self.pause(); p=next(self.cache.glob('source-*.json'))
        data=a.c.read(p);data['body']['counts']['morphemes']=99;a.save_retry(p,data)
        with self.assertRaisesRegex(ValueError,'checkpoint_corrupt'): self.run_audit()

    def test_partial_checkpoint_never_reused(self):
        self.pause(); p=next(self.cache.glob('source-*.json'))
        p.rename(p.with_suffix('.partial'))
        result=self.run_audit()
        self.assertEqual(result['reused_sources'],0)
        self.assertEqual(result['new_sources'],2)

    def test_changed_auditor_rejected(self):
        self.pause()
        with patch.object(a,'code_binding',return_value={'different':'hash'}):
            with self.assertRaisesRegex(ValueError,'checkpoint_binding_changed'): self.run_audit()

    def test_changed_final_rejected(self):
        self.pause();f=a.c.read(self.out/'FINAL.json');f['change']=True;a.save_retry(self.out/'FINAL.json',f)
        with self.assertRaisesRegex(ValueError,'checkpoint_binding_changed'): self.run_audit()

    def test_duplicate_source_rejected(self):
        self.contract['sources']*=2
        a.save_retry(self.out/'CONTRACT.json',self.contract)
        f=a.c.read(self.out/'FINAL.json');f['contract_sha256']=a.c.digest(self.contract);a.save_retry(self.out/'FINAL.json',f)
        with self.assertRaisesRegex(ValueError,'audit_duplicate_source'): self.run_audit()

    def test_duplicate_receipt_rejected(self):
        f=a.c.read(self.out/'FINAL.json');f['receipts'][1]=f['receipts'][0];a.save_retry(self.out/'FINAL.json',f)
        with self.assertRaisesRegex(ValueError,'audit_receipt_cohort'): self.run_audit()

    def test_stop_preserved_and_resume(self):
        self.pause();(self.out/'STOP').write_text('stop')
        self.assertEqual(self.run_audit()['status'],'paused_by_stop_marker')
        self.assertTrue((self.out/'STOP').exists())
        (self.out/'STOP').unlink()
        self.assertEqual(self.run_audit()['reused_sources'],1)

    def test_full_sum_required(self):
        f=a.c.read(self.out/'FINAL.json');f['counts']['modu']['morphemes']=2;a.save_retry(self.out/'FINAL.json',f)
        with self.assertRaisesRegex(ValueError,'audit_full_cohort'): self.run_audit()
        self.assertFalse((self.cache/'AUDIT.json').exists())

    def test_parent_rechecked_after_all_sources(self):
        calls=0
        def gate():
            nonlocal calls
            calls+=1
            return ({} if calls==1 else {'changed':True}), self.contract['sources']
        with self.assertRaisesRegex(ValueError,'audit_parent_changed'):
            a.audit(self.out,self.root,self.contract,gate=gate)
        self.assertFalse((self.cache/'AUDIT.json').exists())

    def test_progress_failure_does_not_erase_completed_sources(self):
        def fail(*args): raise PermissionError('synthetic display failure')
        result=self.run_audit(progress_factory=lambda folder:a.Progress(folder,save=fail))
        self.assertEqual(result['status'],'passed_common_representation')
        self.assertGreater(result['progress_write_errors'],0)
        self.assertEqual(len(list(self.cache.glob('source-*.json'))),2)

    def test_checkpoint_write_failure_preserves_prior_work(self):
        self.pause();original=a.save_retry
        def fail(path,value):
            if Path(path).name.startswith('source-'):raise PermissionError('checkpoint blocked')
            return original(path,value)
        with patch.object(a,'save_retry',side_effect=fail):
            with self.assertRaises(PermissionError):self.run_audit()
        self.assertEqual(len(list(self.cache.glob('source-*.json'))),1)
        self.assertEqual(self.run_audit()['reused_sources'],1)

    def test_original_passed_audit_preserved_without_row_recheck(self):
        result=self.run_audit();a.save_retry(self.out/'AUDIT.json',result)
        before=a.c.sha(self.out/'AUDIT.json')
        with patch.object(a,'validate_source',side_effect=AssertionError('no repeat')):
            self.assertEqual(self.run_audit()['status'],'already_passed_preserved')
        self.assertEqual(a.c.sha(self.out/'AUDIT.json'),before)

    def test_competing_output_lock_rejected(self):
        code="import sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);import bareun33_resumable_audit as a;p=Path(sys.argv[2]);c=a.c.read(p/'CONTRACT.json');a.audit(p,p.parent,c,gate=lambda:({},c['sources']))"
        with a.runner.exclusive(self.out):
            result=subprocess.run([sys.executable,'-c',code,str(Path(a.__file__).parent),str(self.out)],capture_output=True)
        self.assertNotEqual(result.returncode,0)
        self.assertFalse(self.cache.exists())


if __name__=='__main__': unittest.main()
