"""Bounded direct read of one explicitly declared source file; no directory walk."""
import argparse,json,os,sys,tempfile,time,subprocess,hashlib
from pathlib import Path

def probe(path):
    try:
        with open(path,'rb') as f:
            before=os.fstat(f.fileno())
            raw=f.read(65536)
            after=os.fstat(f.fileno())
        if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):
            raise ValueError('Source changed during bounded read')
        return dict(status='exact_file_readable',bytes=before.st_size,prefix_bytes=len(raw),
                    prefix_sha256=hashlib.sha256(raw).hexdigest(),full_file_hashed=len(raw)==before.st_size)
    except FileNotFoundError:
        return dict(status='declared_path_not_found',source_absence_established=False)

def isolated(path,timeout=5):
    folder=Path(tempfile.mkdtemp(prefix='exact_pcm_'))
    (folder/'request.json').write_text(json.dumps(str(path)),encoding='utf-8')
    start=time.monotonic()
    with (folder/'request.json').open('rb') as i,(folder/'result.json').open('wb') as o,(folder/'stderr.log').open('wb') as e:
        child=subprocess.Popen([sys.executable,'-B',str(Path(__file__).resolve()),'--child'],stdin=i,stdout=o,stderr=e)
    try:
        child.wait(timeout=timeout)
        if child.returncode:
            return dict(status='exact_file_error',pid=child.pid,details=(folder/'stderr.log').read_text(encoding='utf-8',errors='replace')[-1000:])
        result=json.loads((folder/'result.json').read_text(encoding='utf-8'))
        result.update(pid=child.pid,elapsed_seconds=time.monotonic()-start)
        return result
    except subprocess.TimeoutExpired:
        confirmed=False
        try:child.kill();child.wait(timeout=2);confirmed=True
        except (subprocess.TimeoutExpired,OSError):pass
        return dict(status='exact_file_timeout',pid=child.pid,exit_confirmed=confirmed,
                    probe_files=str(folder),elapsed_seconds=time.monotonic()-start)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--child',action='store_true');p.add_argument('--plan',type=Path);p.add_argument('--output',type=Path);a=p.parse_args()
    if a.child:print(json.dumps(probe(json.loads(sys.stdin.read()))));sys.exit()
    plan=json.loads(a.plan.read_text(encoding='utf-8-sig'))
    if not 1<=len(plan['files'])<=32:raise ValueError('At most 32 explicit paths per batch')
    if a.output.exists():raise ValueError('Preserve existing receipt')
    rows=[]
    for item in plan['files']:
        if not Path(item['path']).is_absolute() or not item['path'].lower().endswith('.pcm'):raise ValueError('Absolute PCM path required')
        result=isolated(item['path'])
        rows.append(dict(**item,result=result))
        if result['status'] in {'exact_file_timeout','exact_file_error'}:break
    value=dict(status='bounded_exact_path_probe',plan_sha256=hashlib.sha256(a.plan.read_bytes()).hexdigest(),
               results=rows,directory_enumeration=False,source_modified=False,full_coverage_verified=False,delivery_complete=False)
    a.output.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(value,ensure_ascii=False))
