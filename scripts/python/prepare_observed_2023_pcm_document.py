"""Read one already observed official PDF only after PCM copy finishes.

Isolated bounded H read, local PDF extraction/rendering; no source tree scan.
"""
import argparse, hashlib, json, os, subprocess, sys, time
from pathlib import Path
from datetime import datetime, timezone

def save(p,v):
 p=Path(p);t=p.with_suffix('.tmp');t.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');os.replace(t,p)
def now():return datetime.now(timezone.utc).isoformat()
def run(plan_path):
 plan_path=Path(plan_path);plan=json.loads(plan_path.read_text(encoding='utf-8-sig'));out=Path(plan['output'])
 out.mkdir(exist_ok=True)
 import msvcrt
 with (out/'PROCESS.lock').open('a+b') as lock:
  lock.seek(0);lock.write(b'0');lock.flush();lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
  if hashlib.sha256(Path(__file__).read_bytes()).hexdigest()!=plan['runner_sha256']:raise ValueError('Runner changed')
  if (out/'FINAL.json').exists():return
  dep=Path(plan['dependency']);save(out/'STATE.json',dict(status='waiting',updated_at=now(),pid=os.getpid()))
  while not (dep/'FINAL.json').exists():
   if (dep/'ERROR.json').exists():raise ValueError('Prior copy failed')
   time.sleep(15)
  try:
   if json.loads((dep/'FINAL.json').read_text(encoding='utf-8'))['status']!='confirmed_original_pcm_supplement_copied_sha_verified':raise ValueError('Copy incomplete')
   save(out/'STATE.json',dict(status='running',updated_at=now(),pid=os.getpid(),phase='one_observed_pdf_read'))
   request=dict(source=plan['source_pdf'],target=str(out/'official_2023_pcm_wav_v1.1.pdf'))
   save(out/'REQUEST.json',request)
   with (out/'REQUEST.json').open('rb') as inp,(out/'READ_RESULT.json').open('wb') as stdout,(out/'child_stderr.log').open('wb') as stderr:
    child=subprocess.Popen([sys.executable,'-B',__file__,'--child'],stdin=inp,stdout=stdout,stderr=stderr)
   try:child.wait(timeout=10)
   except subprocess.TimeoutExpired:
    confirmed=False
    try:child.kill();child.wait(timeout=2);confirmed=True
    except (OSError,subprocess.TimeoutExpired):pass
    raise RuntimeError('PDF read timed out; child='+str(child.pid)+'; exit_confirmed='+str(confirmed))
   if child.returncode:raise RuntimeError((out/'child_stderr.log').read_text(encoding='utf-8',errors='replace')[-2000:])
   import fitz
   pdf=out/'official_2023_pcm_wav_v1.1.pdf';doc=fitz.open(pdf)
   texts=[p.get_text() for p in doc]
   (out/'PAGES_TEXT.json').write_text(json.dumps([dict(page=i+1,text=t) for i,t in enumerate(texts)],ensure_ascii=False,indent=2),encoding='utf-8')
   selected={0}
   for i,text in enumerate(texts):
    if any(word in text.lower() for word in ['16bit','16 bit','16khz','16 khz','little','침묵','무음','음성 자료','음성자료','pcm 파일']):selected.add(i)
   selected=sorted(selected)[:6]
   for i in selected:doc[i].get_pixmap(matrix=fitz.Matrix(1.4,1.4)).save(out/('page_'+str(i+1)+'.png'))
   save(out/'FINAL.json',dict(status='official_observed_2023_pdf_prepared_for_human_review',at=now(),pages=len(doc),rendered_pages=[i+1 for i in selected],source_pdf=plan['source_pdf'],source_pdf_sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(),
    directory_scan=False,source_modified=False,official_scope_review_complete=False,delivery_complete=False))
   save(out/'STATE.json',dict(status='prepared_for_review',updated_at=now(),pid=os.getpid()))
  except Exception as exc:
   save(out/'ERROR.json',dict(error=str(exc),at=now(),automatic_retry=False));raise
def child():
 request=json.loads(sys.stdin.buffer.read().decode('utf-8'));target=Path(request['target']);partial=target.with_suffix('.pdf.partial')
 if target.exists() or partial.exists():raise ValueError('Preserve existing PDF evidence')
 with open(request['source'],'rb') as source:
  before=os.fstat(source.fileno())
  if not 0<before.st_size<=8*1024*1024:raise ValueError('PDF size bound')
  content=source.read(before.st_size+1);after=os.fstat(source.fileno())
 if len(content)!=before.st_size or (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise ValueError('PDF changed during read')
 if not content.startswith(b'%PDF-'):raise ValueError('Not PDF')
 with partial.open('xb') as f:f.write(content);f.flush();os.fsync(f.fileno())
 os.rename(partial,target)
 print(json.dumps(dict(bytes=len(content),sha256=hashlib.sha256(content).hexdigest(),source_mtime_ns=before.st_mtime_ns)))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--plan');p.add_argument('--child',action='store_true');a=p.parse_args()
 if a.child:child()
 else:run(a.plan)
