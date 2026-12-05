"""Pinned runtime adapter excludes exact preserved generated cache files only."""
import argparse,hashlib,importlib.util,json,os,sys
from pathlib import Path
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main(a):
 if h(a.contract)!=a.contract_sha256:raise ValueError('Adapter contract changed')
 c=json.loads(a.contract.read_text());root=Path(c['package']).resolve()
 for p,d in c['pins'].items():
  if h(Path(p))!=d:raise ValueError('Frozen input changed')
 excluded=set()
 for x in c['generated_cache_exclusions']:
  p=root/x['path']
  if '__pycache__' not in p.parts or p.suffix!='.pyc' or h(p)!=x['sha256']:raise ValueError('Cache exclusion differs')
  excluded.add(p.resolve())
 sys.path.insert(0,str(Path(c['runner']).parent));sys.dont_write_bytecode=True
 s=importlib.util.spec_from_file_location('frozen_incremental_cache_adapter',c['runner']);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
 oldwalk=os.walk
 def filtered(top,*args,**kwargs):
  for current,dirs,files in oldwalk(top,*args,**kwargs):
   yield current,dirs,[f for f in files if (Path(current)/f).resolve() not in excluded]
 m.os.walk=filtered
 plan=json.loads(Path(c['plan']).read_text());m.preflight(root,plan)
 if a.preflight:return dict(status='exact_cache_exclusion_preflight_passed',excluded=len(excluded))
 m.run(argparse.Namespace(package=root,plan=Path(c['plan']),wait=True))
 return dict(status='underlying_incremental_finished',runtime_adapter=True)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--contract',type=Path,required=True);p.add_argument('--contract-sha256',required=True);p.add_argument('--preflight',action='store_true');print(json.dumps(main(p.parse_args())))
