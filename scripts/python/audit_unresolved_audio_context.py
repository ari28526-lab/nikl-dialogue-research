"""Read only the 119 identified saved discourse JSONs; preserve missing identities."""
import argparse,json,hashlib,os,collections
from pathlib import Path
from datetime import datetime,timezone
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def save(p,v):
 t=p.with_suffix('.tmp');t.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');os.replace(t,p)
def now():return datetime.now(timezone.utc).isoformat()
def audit_document(data,missing_ids):
 turns=data['utterances'];by={x['utterance_id']:x for x in turns}
 if len(by)!=len(turns) or not missing_ids<=set(by):raise ValueError('Duplicate or missing native utterance')
 selected=[by[x] for x in missing_ids]
 return dict(discourse_id=data['discourse_id'],native_utterances=len(turns),unresolved_audio_ids=len(selected),entire_discourse_unresolved=len(selected)==len(turns),empty_text=sum(not str(x['original'].get('form','')).strip() for x in selected),note_present=sum(bool(str(x['original'].get('note','')).strip()) for x in selected),analysis_status_counts=dict(collections.Counter(x['analysis']['status'] for x in selected)),turn_order_min=min(x['turn_order'] for x in selected),turn_order_max=max(x['turn_order'] for x in selected),global_source_absence_established=False)
def run(package,out):
 package=Path(package).resolve();out=Path(out);out.mkdir(parents=True,exist_ok=True)
 if (out/'FINAL.json').exists():raise ValueError('Already completed; do not repeat')
 overlay=package/'metadata/original_pcm_supplement_v1/ORIGINAL_AUDIO_LINKS.jsonl'
 rows=[json.loads(x) for x in overlay.read_text(encoding='utf-8').splitlines()];groups={}
 for row in rows:
  if row['pcm_supplement'] is None:groups.setdefault(row['source_json'],[]).append(row)
 if len(groups)!=119 or sum(map(len,groups.values()))!=1436:raise ValueError('Unexpected targeted scope')
 total=0;results=[];bindings={}
 save(out/'CONTRACT.json',dict(overlay_sha256=sha(overlay),runner_sha256=sha(__file__),documents=119,unresolved_audio_ids=1436,source_drive_access=False,max_source_bytes=512*1024*1024,checkpoint_per_document=True,prior_128MiB_attempt_preserved=True))
 progress=out/'PROGRESS.json'
 if progress.exists():
  stored=read(progress);results=stored['results'];bindings=stored['bindings'];total=stored['bytes']
 for rel,items in groups.items():
  if rel in bindings:
   if any(x['source_json_sha256']!=bindings[rel] for x in items):raise ValueError('Stored evidence mismatch')
   continue
  p=package/rel
  if not p.resolve().is_relative_to(package) or '..' in Path(rel).parts:raise ValueError('Unsafe discourse path')
  size=p.stat().st_size;total+=size
  if size>8*1024*1024 or total>512*1024*1024:raise ValueError('Targeted source size guard')
  raw=p.read_bytes();digest=hashlib.sha256(raw).hexdigest()
  if len(raw)!=size or any(x['source_json_sha256']!=digest for x in items):raise ValueError('Saved source changed')
  result=audit_document(json.loads(raw),{x['utterance_id'] for x in items});result['year']=items[0]['year'];result['source_relative_path']=rel;results.append(result);bindings[rel]=digest
  save(progress,dict(results=results,bindings=bindings,bytes=total))
  save(out/'STATE.json',dict(status='running',phase='targeted_saved_json_audit',pid=os.getpid(),updated_at=now(),documents=len(results),total_documents=119,bytes=total))
 save(out/'DOCUMENTS.json',results)
 final=dict(status='targeted_saved_audio_gap_context_audited_source_identity_pending',completed_at=now(),documents=len(results),bytes=total,unresolved_audio_ids=1436,entire_missing_discourses=sum(x['entire_discourse_unresolved'] for x in results),missing_empty_text=sum(x['empty_text'] for x in results),documents_sha256=sha(out/'DOCUMENTS.json'),source_sha256=bindings,source_drive_access=False,source_modified=False,global_source_absence_established=False,delivery_complete=False,next_step='Use version-specific documented source identities to resolve remaining audio; do not infer absence from counts or note presence')
 save(out/'FINAL.json',final);save(out/'STATE.json',dict(status='completed_source_identity_pending',phase='finished',pid=os.getpid(),updated_at=now(),documents=len(results),bytes=total,delivery_complete=False))
 print(json.dumps({k:final[k] for k in ['status','documents','bytes','entire_missing_discourses','missing_empty_text']}))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--package',required=True);p.add_argument('--output',required=True);a=p.parse_args();run(a.package,a.output)
