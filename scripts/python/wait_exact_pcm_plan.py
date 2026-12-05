"""Start one pinned exact-file plan after the preceding source check completes."""
import argparse,json,os,time,msvcrt
from pathlib import Path
from datetime import datetime,timezone
from check_exact_pcm_plan import run,save,sha
def main(contractpath,out):
    c=json.loads(contractpath.read_text(encoding='utf-8'))
    for path,digest in c['pinned_files'].items():
        if sha(Path(path))!=digest:raise ValueError('Pinned runtime differs')
    with (out/'WAIT.lock').open('a+b') as lock:
        lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        try:
            dep=Path(c['dependency'])
            while not (dep/'FINAL.json').exists():
                if (dep/'ERROR.json').exists():raise RuntimeError('Dependency error; no restart or concurrent audio probe')
                save(out/'STATE.json',dict(status='waiting_for_2020_other_parts',pid=os.getpid(),updated_at=datetime.now(timezone.utc).isoformat(),delivery_complete=False))
                time.sleep(15)
            f=json.loads((dep/'FINAL.json').read_text(encoding='utf-8'))
            if f['status']!='observed_root_source_checks_complete' or f['contract']['plan_sha256']!=c['dependency_plan_sha256']:raise ValueError('Dependency binding differs')
            for path,digest in c['pinned_files'].items():
                if sha(Path(path))!=digest:raise ValueError('Pinned inputs changed while waiting')
            save(out/'DEPENDENCY.json',dict(path=str(dep/'FINAL.json'),sha256=sha(dep/'FINAL.json'),status=f['status']))
            run(Path(c['plan']),out)
        except Exception as e:save(out/'ERROR.json',dict(error=str(e),pid=os.getpid()));raise
        finally:lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--contract',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();main(a.contract,a.output)
