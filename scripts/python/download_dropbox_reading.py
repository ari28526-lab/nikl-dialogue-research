"""Download authorized papers using fresh connector tickets; never log URLs."""
import json, urllib.request, sys, hashlib
from pathlib import Path
base=Path('outputs/readray_morphophonology_20261101/dropbox_additions')
ticket=base/'download_ticket.json'
rows=json.loads(ticket.read_text(encoding='utf-8'))['entries']
dst=base/'sources';dst.mkdir(exist_ok=True)
manifest=base/'download_manifest.json'
saved=json.loads(manifest.read_text(encoding='utf-8')) if manifest.exists() else []
for row in rows:
    path=dst/row['name']
    if len(str(path.resolve()))>245:
        path=dst/(Path(row['name']).stem[:75]+'_'+hashlib.sha256(row['name'].encode()).hexdigest()[:10]+Path(row['name']).suffix)
    if not path.exists() or path.stat().st_size!=row['size']:
        with urllib.request.urlopen(row['download_url'],timeout=60) as response, path.open('wb') as out:
            while chunk:=response.read(1024*1024):out.write(chunk)
    assert path.stat().st_size==row['size'], row['name']
    saved=[x for x in saved if x['id']!=row['id']]
    saved.append({k:v for k,v in row.items() if k not in ('download_url','expiration_in_sec')}|{'local_path':str(path)})
    manifest.write_text(json.dumps(saved,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'name':row['name'],'bytes':path.stat().st_size},ensure_ascii=True))
ticket.unlink()
