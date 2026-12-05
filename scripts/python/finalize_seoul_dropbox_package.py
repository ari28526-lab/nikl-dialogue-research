"""Add final QA/decision records to the authorized Dropbox package manifest."""
import hashlib
import json
import shutil
from pathlib import Path

PROJECT=Path(__file__).resolve().parents[2]
DEST=Path.home()/'Dropbox/서울코퍼스_7현상_검색프로젝트_20260914'

def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def main():
    manifest_path=DEST/'PACKAGE_MANIFEST.json'
    result=json.loads(manifest_path.read_text('utf-8'))
    rows={r['path']:r for r in result['records']}
    names=['docs/decisions/DECISION_seoul_search_qmd_20260914.md',
       'outputs/seoul_search_20260914/HTML_VALIDATION.json',
       'outputs/seoul_search_20260914/PDF_VALIDATION.json',
       'outputs/seoul_search_20260914/SEARCH_VALIDATION.json',
       'outputs/seoul_search_20260914/MEDIA_VALIDATION.json',
       'outputs/seoul_search_20260914/PORTABILITY_VALIDATION.json',
       'scripts/python/finalize_seoul_dropbox_package.py']
    for rel in names:
        src=PROJECT/rel;dst=DEST/rel
        assert src.is_file()
        dst.parent.mkdir(parents=True,exist_ok=True)
        if dst.exists():assert sha(dst)==sha(src), f'Destination differs: {rel}'
        else:shutil.copy2(src,dst)
        h=sha(src);assert sha(dst)==h
        rows[rel]=dict(path=rel,bytes=src.stat().st_size,sha256=h)
    result['records']=sorted(rows.values(),key=lambda r:r['path'])
    result['files']=len(rows);result['bytes']=sum(r['bytes'] for r in rows.values())
    # Re-list all destination files: catch omission, not just successful copy calls.
    actual={p.relative_to(DEST).as_posix():p.stat().st_size for p in DEST.rglob('*') if p.is_file() and p.name!='PACKAGE_MANIFEST.json'}
    assert all(actual.get(r['path'])==r['bytes'] for r in rows.values())
    result['destination_relisted_all_expected_present']=True
    manifest_path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    (PROJECT/'outputs/seoul_search_20260914/DROPBOX_COPY_VERIFICATION.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='records'},ensure_ascii=False))

if __name__=='__main__':main()
