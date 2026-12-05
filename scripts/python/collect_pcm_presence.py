"""Combine explicit path evidence without declaring global source absence."""
import json,time,os,argparse,msvcrt
from pathlib import Path
from datetime import datetime,timezone
from check_exact_pcm_plan import save,sha
def merge(gaps,batches):
    rows={x['utterance_id']:dict(x,source_pcm_presence='not_found_in_checked_roots',source_pcm_absence_established=False) for x in gaps}
    if len(rows)!=len(gaps):raise ValueError('Duplicate gap ID')
    for batch in batches:
        for x in batch:
            uid=x['utterance_id']
            if uid not in rows:raise ValueError('Unknown gap ID')
            attempts=x.get('attempts',[dict(path=x.get('path'),result=x.get('result',{}))])
            for attempt in attempts:
                if attempt['result'].get('status')=='exact_file_readable':
                    rows[uid].update(source_pcm_presence='directly_readable',source_pcm_path=attempt['path'],read_evidence=attempt['result'])
    return list(rows.values())
def main(cp,out):
    c=json.loads(cp.read_text(encoding='utf-8'))
    with (out/'PROCESS.lock').open('a+b') as lock:
        lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        try:
            while True:
                for stage in c['dependencies']:
                    if (Path(stage)/'ERROR.json').exists():raise RuntimeError('Source check dependency failed; no automatic retry')
                if all((Path(x)/'FINAL.json').exists() for x in c['dependencies']):break
                save(out/'STATE.json',dict(status='waiting_for_sequential_pcm_checks',pid=os.getpid(),updated_at=datetime.now(timezone.utc).isoformat(),delivery_complete=False));time.sleep(15)
            for path,digest in c['pinned_files'].items():
                if sha(Path(path))!=digest:raise ValueError('Frozen input changed')
            inputs={};batches=[]
            for path in c['result_files']:
                p=Path(path);inputs[path]=sha(p);batches.append(json.loads(p.read_text(encoding='utf-8-sig'))['results'])
            gaps=[json.loads(x) for x in Path(c['gap_listing']).read_text(encoding='utf-8').splitlines()]
            if len(gaps)!=2995:raise ValueError('Gap scope differs')
            for stage in c['dependencies']:
                fp=Path(stage)/'FINAL.json';f=json.loads(fp.read_text(encoding='utf-8'))
                if f['results_sha256']!=sha(Path(stage)/'PROGRESS.json'):raise ValueError('Progress receipt changed')
                if f['checked']!=c['expected_checked'][stage]:raise ValueError('Incomplete source check')
                inputs[str(fp)]=sha(fp)
            rows=merge(gaps,batches);counts={}
            target=out/'PCM_PRESENCE.jsonl'
            with target.open('w',encoding='utf-8') as f:
                for row in rows:
                    f.write(json.dumps(row,ensure_ascii=False)+'\n')
                    key=row['year']+'|'+row['source_pcm_presence'];counts[key]=counts.get(key,0)+1
            for path,digest in inputs.items():
                if sha(Path(path))!=digest:raise ValueError('Evidence changed during consolidation')
            final=dict(status='declared_gap_source_presence_consolidated',ids=len(rows),counts=counts,listing_sha256=sha(target),input_sha256=inputs,source_modified=False,source_absence_inferred=False,full_audio_coverage_verified=False,delivery_complete=False,next_step='Recover confirmed original clips in an additive package and document observed-root misses with official year-specific provenance')
            save(out/'FINAL.json',final);save(out/'STATE.json',dict(status=final['status'],pid=os.getpid(),updated_at=datetime.now(timezone.utc).isoformat(),delivery_complete=False))
        except Exception as e:save(out/'ERROR.json',dict(error=str(e),pid=os.getpid()));raise
        finally:lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--contract',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();main(a.contract,a.output)
