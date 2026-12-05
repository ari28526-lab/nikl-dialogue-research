"""Bounded archive metadata and selected JSON identities; never audio extraction."""
import json,zipfile,hashlib,os,sys,subprocess,time
from pathlib import Path
import read_bounded_archive_documents as bounded
def audit(source,groups):
 with open(source,'rb') as f:
  before=os.fstat(f.fileno());entries,central=bounded.eocd(f)
  if central>4*1024*1024 or entries>30000:
   return dict(status='archive_metadata_guard',entries=entries,central_bytes=central,source_modified=False,source_absence_established=False)
  rows=[];read_bytes=0
  with zipfile.ZipFile(f) as z:
   infos=z.infolist();names={}
   for i in infos:
    if i.filename.lower().endswith('.json'):names.setdefault(Path(i.filename).stem,[]).append(i)
   for doc,ids in groups.items():
    candidates=names.get(doc,[])
    if len(candidates)>1:raise ValueError('Duplicate source document')
    if not candidates:
     rows.append(dict(document_id=doc,status='not_in_archive_json_names',requested_ids=ids));continue
    i=candidates[0]
    if i.file_size>2*1024*1024 or read_bytes+i.file_size>32*1024*1024:raise ValueError('Selected JSON byte limit')
    raw=z.read(i);read_bytes+=len(raw);data=json.loads(raw.decode('utf-8-sig'))
    turns=[u for d in data['document'] for u in d['utterance']];by={u['id']:u for u in turns}
    if len(by)!=len(turns):raise ValueError('Duplicate archive utterance IDs')
    rows.append(dict(document_id=doc,status='selected_json_ids_checked',archive_member=i.filename,source_json_sha256=hashlib.sha256(raw).hexdigest(),native_utterances=len(turns),requested_ids=ids,present_ids=[u for u in ids if u in by],absent_ids=[u for u in ids if u not in by],source_absence_established=False))
  after=os.fstat(f.fileno())
  if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise ValueError('Archive changed')
 return dict(status='targeted_archive_json_identity_check_complete',archive_bytes=before.st_size,central_bytes=central,entries=entries,selected_json_bytes=read_bytes,rows=rows,archive_full_sha_performed=False,source_modified=False,source_absence_established=False,delivery_complete=False)
def run(plan_path,out):
 out=Path(out);out.mkdir(parents=True,exist_ok=True)
 if (out/'FINAL.json').exists():raise ValueError('Already completed')
 plan=json.loads(Path(plan_path).read_text(encoding='utf-8-sig'))
 request=out/'request.json';request.write_text(json.dumps(plan,ensure_ascii=True),encoding='utf-8')
 with request.open('rb') as i,(out/'child_result.json').open('wb') as o,(out/'child_stderr.log').open('wb') as e:
  child=subprocess.Popen([sys.executable,'-B',__file__,'--child'],stdin=i,stdout=o,stderr=e)
 (out/'STATE.json').write_text(json.dumps(dict(status='running',pid=os.getpid(),child_pid=child.pid,phase='targeted_archive_json_ids')),encoding='utf-8')
 try:
  child.wait(timeout=30)
  if child.returncode:raise RuntimeError((out/'child_stderr.log').read_text(encoding='utf-8',errors='replace')[-1200:])
  result=json.loads((out/'child_result.json').read_text(encoding='utf-8'))
 except subprocess.TimeoutExpired:
  confirmed=False
  try:child.kill();child.wait(timeout=2);confirmed=True
  except (OSError,subprocess.TimeoutExpired):pass
  result=dict(status='targeted_archive_timeout',child_pid=child.pid,exit_confirmed=confirmed,source_absence_established=False)
 result.update(plan_sha256=hashlib.sha256(Path(plan_path).read_bytes()).hexdigest(),runner_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),completed_at=__import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat())
 (out/'FINAL.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
 (out/'STATE.json').write_text(json.dumps(dict(status=result['status'],phase='finished',pid=os.getpid(),updated_at=result['completed_at'],delivery_complete=False)),encoding='utf-8')
 print(json.dumps({k:result[k] for k in ['status','completed_at']}))
if __name__=='__main__':
 if sys.argv[1]=='--child':
  p=json.loads(sys.stdin.buffer.read().decode('utf-8'));print(json.dumps(audit(p['source_archive'],p['groups']),ensure_ascii=True))
 else:run(sys.argv[1],sys.argv[2])
