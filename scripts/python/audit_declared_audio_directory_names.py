"""One bounded names-only inventory of explicitly identified 2023 discourse folders."""
import json,os,sys,subprocess,time,hashlib
from pathlib import Path
from datetime import datetime,timezone
def inventory(path,doc):
 names=[]
 with os.scandir(path) as entries:
  for e in entries:
   names.append(e.name)
   if len(names)>2000:raise ValueError('Per-discourse 2000 name guard; no retry')
 ids=sorted(n[:-4] for n in names if n.lower().endswith('.pcm') and n.startswith(doc+'.'))
 return dict(status='declared_directory_names_complete',names_seen=len(names),pcm_name_ids=ids,name_list_sha256=hashlib.sha256(json.dumps(sorted(names),ensure_ascii=True).encode()).hexdigest(),child_stat_performed=False,source_modified=False,source_absence_established=False)
def save(p,v):
 t=p.with_suffix('.tmp');t.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');os.replace(t,p)
def now():return datetime.now(timezone.utc).isoformat()
def run(planpath,out):
 out=Path(out);out.mkdir(parents=True,exist_ok=True);plan=json.loads(Path(planpath).read_text(encoding='utf-8-sig'));results=[];total=0
 if (out/'FINAL.json').exists():raise ValueError('Already completed')
 contract=dict(plan_sha256=hashlib.sha256(Path(planpath).read_bytes()).hexdigest(),runner_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),maximum_documents=118,per_document_names=2000,total_names=100000,child_timeout_seconds=5)
 save(out/'CONTRACT.json',contract)
 if not 1<=len(plan['documents'])<=118:raise ValueError('Declared document limit')
 for item in plan['documents']:
  request=out/'child_request.json';save(request,item)
  with request.open('rb') as i,(out/'child_result.json').open('wb') as o,(out/'child_stderr.log').open('wb') as e:
   child=subprocess.Popen([sys.executable,'-B',__file__,'--child'],stdin=i,stdout=o,stderr=e)
  try:
   child.wait(timeout=5)
   if child.returncode:raise RuntimeError((out/'child_stderr.log').read_text(encoding='utf-8',errors='replace')[-700:])
   result=json.loads((out/'child_result.json').read_text(encoding='utf-8'))
  except subprocess.TimeoutExpired:
   confirmed=False
   try:child.kill();child.wait(timeout=2);confirmed=True
   except (OSError,subprocess.TimeoutExpired):pass
   save(out/'ERROR.json',dict(status='directory_names_timeout',pid=child.pid,exit_confirmed=confirmed,path=item['path'],updated_at=now()));raise RuntimeError('Source names timeout; stop without retry')
  total+=result['names_seen']
  if total>100000:raise ValueError('Total metadata guard')
  result.update(document_id=item['document_id'],path=item['path'],requested_ids=item['requested_ids'],requested_ids_in_names=sorted(set(item['requested_ids'])&set(result['pcm_name_ids'])),requested_ids_not_in_declared_directory=sorted(set(item['requested_ids'])-set(result['pcm_name_ids'])))
  results.append(result);save(out/'PROGRESS.json',dict(contract=contract,results=results));save(out/'STATE.json',dict(status='running',phase='names_only_targeted_inventory',pid=os.getpid(),updated_at=now(),documents=len(results),total_documents=len(plan['documents']),names_seen=total))
 save(out/'FINAL.json',dict(status='targeted_declared_audio_directory_names_audited',completed_at=now(),documents=len(results),names_seen=total,requested_ids_found=sum(len(x['requested_ids_in_names']) for x in results),requested_ids_not_in_declared_directories=sum(len(x['requested_ids_not_in_declared_directory']) for x in results),progress_sha256=hashlib.sha256((out/'PROGRESS.json').read_bytes()).hexdigest(),contract=contract,source_absence_established=False,delivery_complete=False))
 save(out/'STATE.json',dict(status='targeted_declared_audio_directory_names_audited',phase='finished',pid=os.getpid(),updated_at=now(),documents=len(results),names_seen=total,delivery_complete=False))
if __name__=='__main__':
 if sys.argv[1]=='--child':
  p=json.loads(sys.stdin.buffer.read().decode('utf-8'));print(json.dumps(inventory(p['path'],p['document_id']),ensure_ascii=True))
 else:run(sys.argv[1],sys.argv[2])
