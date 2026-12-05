"""Sequential explicit candidate-path checks, preserving committed read receipts."""
import argparse,json,os,time,hashlib,msvcrt
from pathlib import Path
from datetime import datetime,timezone
from probe_exact_pcm_file import isolated

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):
    tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');os.replace(tmp,p)
def run(planpath,out):
    plan=json.loads(planpath.read_text(encoding='utf-8-sig'));items=plan['files']
    if not 1<=len(items)<=3000 or len({x['utterance_id'] for x in items})!=len(items):raise ValueError('Explicit unique bound')
    for item in items:
        if not Path(item['path']).is_absolute() or not item['path'].lower().endswith('.pcm'):raise ValueError('Absolute PCM paths required')
    out.mkdir(exist_ok=True,parents=True)
    contract=dict(plan_sha256=sha(planpath),runner_sha256=sha(Path(__file__)),helper_sha256=sha(Path(__file__).with_name('probe_exact_pcm_file.py')))
    cp=out/'CONTRACT.json'
    if cp.exists() and json.loads(cp.read_text(encoding='utf-8'))!=contract:raise ValueError('Binding changed; preserve output')
    if not cp.exists():save(cp,contract)
    with (out/'PROCESS.lock').open('a+b') as lock:
        lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        try:
            progress=out/'PROGRESS.json';rows=[]
            if progress.exists():rows=json.loads(progress.read_text(encoding='utf-8'))['results']
            if [x['utterance_id'] for x in rows]!=[x['utterance_id'] for x in items[:len(rows)]]:raise ValueError('Committed prefix changed')
            for item in items[len(rows):]:
                r=isolated(item['path'],5);rows.append(dict(**item,result=r))
                if len(rows)%32==0 or r['status'] in {'exact_file_timeout','exact_file_error'}:
                    save(progress,dict(contract=contract,results=rows))
                    save(out/'STATE.json',dict(status='checking_explicit_candidate_files',pid=os.getpid(),checked=len(rows),total=len(items),updated_at=datetime.now(timezone.utc).isoformat(),directory_enumeration=False,delivery_complete=False))
                if r['status'] in {'exact_file_timeout','exact_file_error'}:raise RuntimeError('Direct-file read failed; stopped without retry: '+r['status'])
            save(progress,dict(contract=contract,results=rows))
            counts={}
            for row in rows:counts[row['result']['status']]=counts.get(row['result']['status'],0)+1
            final=dict(status='explicit_candidate_path_checks_complete',counts=counts,checked=len(rows),contract=contract,results_sha256=sha(progress),candidate_root_scope=plan['candidate_root_scope'],directory_enumeration=False,source_modified=False,full_coverage_verified=False,delivery_complete=False,not_found_is_not_global_absence=True)
            save(out/'FINAL.json',final);save(out/'STATE.json',dict(status=final['status'],pid=os.getpid(),checked=len(rows),total=len(items),updated_at=datetime.now(timezone.utc).isoformat(),delivery_complete=False))
        except Exception as e:save(out/'ERROR.json',dict(error=str(e),pid=os.getpid(),checked=len(rows)));raise
        finally:lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--plan',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.plan,a.output)
