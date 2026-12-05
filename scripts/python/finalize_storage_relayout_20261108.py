"""Build a reviewable storage plan from read-only inventories. No volume mutations."""
from pathlib import Path
import hashlib
import json
import argparse
import time

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'outputs/reports/storage_relayout_20261108'

def read(path):return json.loads(path.read_text('utf8'))
def publish_decision(plan):
    (OUT/'layout_plan.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2)+'\n','utf8')
    decision=dict(schema='research_storage_relayout_decision.v1',date='2026-11-08',status=plan['status'],
        plan='outputs/reports/storage_relayout_20261108/layout_plan.json',plan_sha256=hashlib.sha256((OUT/'layout_plan.json').read_bytes()).hexdigest(),
        roles=dict(C='code_review_judgment_records',F='active_research_SSD',H='original_backup_plus_separate_derived_version_archive'),
        selected_scope=plan.get('selected_scope','old_Bareun_versions_then_past_delivery_artifacts'),source_data_moved=False,prosody_still_paused=True,
        execution_requires='reviewed_copy_first_SHA_verification_and_source_path_cutover',
        invariants=['340_catalog_unchanged','original_recordings_alignment_and_human_judgments_retained','existing_H_contents_preserved','prosody_DB_WAL_SHM_retained'])
    (ROOT/'docs/decisions/PLAN_storage_relayout_20261108.json').write_text(json.dumps(decision,ensure_ascii=False,indent=2)+'\n','utf8')

def main():
    plan=read(OUT/'layout_plan.json')
    if not (OUT/'candidate_inventory.json').is_file():
        plan['status']='layout_ready_size_check_running_no_moves'
        plan['inventory_status']='running'
        plan['copy_gate']='대상별 용량 집계와 H 잔여 공간 검증이 완료되기 전에는 실제 복사를 시작하지 않는다.'
        publish_decision(plan)
        print(json.dumps(dict(status=plan['status'],moves=0,inventory_pending=True)));return
    inventory=read(OUT/'candidate_inventory.json')
    rows={x['name']:x for x in inventory['items']}
    invalid=[n for n,x in rows.items() if x['status']!='complete']
    if invalid:raise ValueError('Incomplete or skipped source entries: '+','.join(invalid))
    phase_names=[['bareun33_20261014'],['current_cloud_20260926'],plan['third_phase_review_candidates']]
    total_bytes=total_files=0;phases=[];gib=1024**3
    reserve=plan['capacity_policy_proposed']['H_free_reserve_gib']*gib
    snapshot=plan['capacity_policy_proposed']['prosody_raw_snapshot_bytes_observed']
    for i,names in enumerate(phase_names,1):
        data=[rows[n] for n in names];size=sum(x['bytes'] for x in data);files=sum(x['files'] for x in data)
        total_bytes+=size;total_files+=files
        # Rounded allocation is a conservative planning allowance, not a measured physical size.
        allowance=total_files*4096
        left=plan['volumes']['H']['free_bytes_observed']-total_bytes-allowance-snapshot
        phases.append(dict(phase=i,items=names,logical_bytes=size,files=files,cumulative_logical_bytes=total_bytes,
            H_free_after_with_snapshot_and_allocation_allowance_gib=round(left/gib,2),
            H_reserve_100gib_passed=left>=reserve))
    plan['inventory_recorded_at']=inventory['recorded_at'];plan['inventories']=list(rows.values())
    plan['phase_capacity']=phases
    plan['status']='ready_for_review_no_moves' if all(x['H_reserve_100gib_passed'] for x in phases) else 'capacity_limited_review_no_moves'
    plan['total_candidate_logical_gib']=round(total_bytes/gib,2)
    plan['potential_F_recovery_logical_gib']=round(total_bytes/gib,2)
    plan['F_target_150gib_from_candidates_only']=total_bytes>=150*gib
    plan['actual_reclaimed_space_measured']=False
    plan['mutations_performed']=[]
    plan['inventory_status']='complete'
    publish_decision(plan)
    print(json.dumps(dict(status=plan['status'],total_candidate_gib=plan['total_candidate_logical_gib'],phases=phases),ensure_ascii=False))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--wait',action='store_true');args=parser.parse_args()
    if args.wait:
        deadline=time.monotonic()+3600
        while not (OUT/'candidate_inventory.json').is_file() and time.monotonic()<deadline:time.sleep(20)
    main()
