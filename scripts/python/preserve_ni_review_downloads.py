"""Copy NI JSON/CSV exports into the project without overwriting distinct versions."""
from pathlib import Path
import csv, hashlib, json, shutil
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'outputs/ni_research_preparation_20261012'
DEST=OUT/'saved_downloads'
SOURCE=Path.home()/'Downloads'
DEST.mkdir(parents=True,exist_ok=True)
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def load(path): return json.loads(path.read_text(encoding='utf-8-sig'))
receipt_path=OUT/'DOWNLOAD_RECEIPTS.json'
receipt=load(receipt_path) if receipt_path.exists() else {'schema':'ni_download_preservation.v1','copies':[]}
summaries=[]
for src in sorted(SOURCE.iterdir()):
    if not src.is_file() or not src.name.upper().startswith('NI') or src.suffix.lower() not in ['.json','.csv']: continue
    info={'source_name':src.name,'source_modified_at':datetime.fromtimestamp(src.stat().st_mtime,timezone.utc).isoformat(),'bytes':src.stat().st_size,'sha256':sha(src),'automatic_promotion':False}
    try:
        if src.suffix.lower()=='.json':
            content=load(src); info['schema']=content.get('schema') if isinstance(content,dict) else None
            records=content.get('records',[]) if isinstance(content,dict) else []
        else:
            with src.open(encoding='utf-8-sig',newline='')as f: records=list(csv.DictReader(f))
        if records:
            info['records']=len(records)
            info['unreviewed_records']=sum(r.get('eligibility') in ['미검토','unreviewed','',None] and r.get('realization') in ['미검토','unreviewed','',None] for r in records)
            info['with_notes']=sum(bool(r.get('notes','').strip())for r in records)
            info['interpretation']='preserved_as_received_not_yet_verified_against_project'
    except (ValueError,UnicodeError,AttributeError,TypeError): info['interpretation']='format_requires_manual_review'
    target=DEST/(src.stem+'__'+info['sha256'][:12]+src.suffix.lower())
    if target.exists(): assert sha(target)==info['sha256']
    else: shutil.copy2(src,target)
    assert sha(target)==info['sha256']
    info['project_path']=target.relative_to(ROOT).as_posix()
    if not any(x['source_name']==info['source_name'] and x['sha256']==info['sha256']for x in receipt['copies']): receipt['copies'].append(info)
    summaries.append(info)
receipt['last_checked_at']=datetime.now(timezone.utc).isoformat()
receipt['source_files_deleted']=False
receipt_path.write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
index_path=ROOT/'docs/reviews/NI_RESEARCH_PREPARATION_20261012.json'
index=load(index_path)
for p in [receipt_path,*DEST.iterdir()]:
    if not p.is_file(): continue
    row={'path':p.relative_to(ROOT).as_posix(),'bytes':p.stat().st_size,'sha256':sha(p)}
    index['outputs']=[x for x in index['outputs']if x['path']!=row['path']]+[row]
index_path.write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'files_preserved':len(summaries),'files':summaries},ensure_ascii=False))
