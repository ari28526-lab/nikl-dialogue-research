"""Finite 30-minute observation of the already-running archival copy."""
from datetime import datetime
import os
from pathlib import Path
import sys
import time

from research_storage_io import read,save

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'outputs/reports/layered_upgrade_340_20261108'


def estimate(first,last,total):
    seconds=last['time']-first['time'];files=last['copied']-first['copied']
    if seconds<=0 or files<=0:return None
    rate=files/seconds
    return dict(window_seconds=round(seconds),window_copied_files=files,files_per_second=round(rate,3),
                remaining_files=max(0,total-last['copied']),
                remaining_days_if_same_file_mix=round(max(0,total-last['copied'])/rate/86400,2),
                projection_assumes_unchanged_file_size_and_metadata_mix=True)


def main():
    lock=OUT/'COPY_RATE_OBSERVER.lock'
    with lock.open('x',encoding='utf8') as f:f.write(str(os.getpid()))
    samples=[];first=None;began=time.time();target=OUT/'bareun32_copy_rate.json'
    try:
        while time.time()-began<12*3600:
            state=read(OUT/'archive_continuation.json')
            if state.get('status')=='paused_requires_inspection':
                raise RuntimeError('Archival copy paused: '+state.get('error','unknown'))
            path=OUT/'archive_current_cloud_20260926_progress.json'
            p=read(path) if path.exists() else {}
            stamp=datetime.now().astimezone().isoformat()
            if p.get('phase')=='copy_and_SHA_readback':
                sample=dict(time=time.time(),copied=p['copied_files'])
                if first is None:first=sample
                samples.append(dict(at=stamp,**sample))
                rate=estimate(first,sample,p['total_files'])
                complete=sample['time']-first['time']>=1800 or sample['copied']>=p['total_files']
                save(target,dict(status='observation_complete' if complete else 'observing_first_30_minutes',
                    total_files=p['total_files'],latest_copied_files=sample['copied'],rate=rate,samples=samples,
                    original_corpus_modified=False,production_runner_changed=False))
                if complete:return
            elif first is None:
                save(target,dict(status='waiting_for_copy_start',recorded_at=stamp,source_enumeration=p,
                                 production_runner_changed=False))
            time.sleep(60)
        raise TimeoutError('Copy did not produce a complete observation window in 12 hours')
    except BaseException as exc:
        save(target,dict(status='observation_paused',error=repr(exc),samples=samples))
        raise
    finally:lock.unlink(missing_ok=True)


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8');main()
