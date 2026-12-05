"""Explicit alternate-root source checks; no directory traversal."""
import json,os,msvcrt,argparse,hashlib
from pathlib import Path
from datetime import datetime,timezone
from probe_exact_pcm_file import isolated
from check_exact_pcm_plan import save,sha
def check(item,reader=isolated):
    attempts=[]
    for path in item['paths']:
        r=reader(path,5);attempts.append(dict(path=path,result=r))
        if r['status']=='exact_file_readable':return dict(utterance_id=item['utterance_id'],status='source_file_readable',attempts=attempts)
        if r['status']!='declared_path_not_found':raise RuntimeError(json.dumps(attempts))
    return dict(utterance_id=item['utterance_id'],status='unresolved_in_declared_roots',attempts=attempts,source_absence_established=False)
def run(planpath,out):
    plan=json.loads(planpath.read_text(encoding='utf-8-sig'));items=plan['files']
    if not 1<=len(items)<=3000 or len({x['utterance_id'] for x in items})!=len(items):raise ValueError('Explicit unique IDs required')
    for x in items:
        if not 1<=len(x['paths'])<=3 or any(not Path(p).is_absolute() or not p.lower().endswith('.pcm') for p in x['paths']):raise ValueError('At most three declared absolute PCM candidates')
    out.mkdir(exist_ok=True,parents=True)
    contract=dict(plan_sha256=sha(planpath),runner_sha256=sha(Path(__file__)),helper_sha256=sha(Path(__file__).with_name('probe_exact_pcm_file.py')),io_helper_sha256=sha(Path(__file__).with_name('check_exact_pcm_plan.py')))
    cp=out/'CONTRACT.json'
    if cp.exists() and json.loads(cp.read_text(encoding='utf-8'))!=contract:raise ValueError('Frozen contract differs')
    if not cp.exists():save(cp,contract)
    with (out/'PROCESS.lock').open('a+b') as lock:
        lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        rows=[]
        try:
            progress=out/'PROGRESS.json'
            if progress.exists():
                old=json.loads(progress.read_text(encoding='utf-8'))
                if old['contract']!=contract:raise ValueError('Progress binding differs')
                rows=old['results']
            if [x['utterance_id'] for x in rows]!=[x['utterance_id'] for x in items[:len(rows)]]:raise ValueError('Prefix differs')
            for item in items[len(rows):]:
                rows.append(check(item))
                if len(rows)%32==0:
                    save(progress,dict(contract=contract,results=rows))
                    save(out/'STATE.json',dict(status='checking_observed_source_roots',pid=os.getpid(),checked=len(rows),total=len(items),updated_at=datetime.now(timezone.utc).isoformat(),delivery_complete=False))
            save(progress,dict(contract=contract,results=rows))
            counts={}
            for x in rows:counts[x['status']]=counts.get(x['status'],0)+1
            final=dict(status='observed_root_source_checks_complete',counts=counts,checked=len(rows),contract=contract,results_sha256=sha(progress),source_absence_inferred=False,full_coverage_verified=False,source_modified=False,delivery_complete=False)
            save(out/'FINAL.json',final);save(out/'STATE.json',dict(status=final['status'],pid=os.getpid(),checked=len(rows),total=len(items),updated_at=datetime.now(timezone.utc).isoformat(),delivery_complete=False))
        except Exception as e:save(out/'ERROR.json',dict(error=str(e),pid=os.getpid(),checked=len(rows)));raise
        finally:lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--plan',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.plan,a.output)
