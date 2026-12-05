"""Download only explicitly catalogued public paper URLs; preserve results."""
import concurrent.futures, hashlib, json, urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; W=ROOT/'work/literature_seoul_modu_20261024'
DEST=W/'public_pdfs'; DEST.mkdir(parents=True,exist_ok=True)
def get(r):
    out={'key':r['key'],'url':r['pdf_url']}; p=DEST/(r['key']+'.pdf')
    try:
        if not p.exists():
            request=urllib.request.Request(r['pdf_url'],headers={'User-Agent':'Mozilla/5.0 (research bibliography collection)'})
            with urllib.request.urlopen(request,timeout=25) as response:data=response.read(30*1024*1024+1)
            if len(data)>30*1024*1024 or not data.startswith(b'%PDF-'):raise ValueError('Not a PDF or exceeds 30 MiB')
            p.write_bytes(data)
        with p.open('rb') as f:h=hashlib.file_digest(f,'sha256').hexdigest()
        return {**out,'status':'downloaded','path':str(p),'bytes':p.stat().st_size,'sha256':h}
    except Exception as e:return {**out,'status':'unavailable','reason':str(e)[:220]}
rows=json.loads((W/'external_seed.json').read_text(encoding='utf-8'))
results=[]
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    for result in pool.map(get,[r for r in rows if r.get('pdf_url')]):
        results.append(result); print(json.dumps(result,ensure_ascii=False),flush=True)
(W/'public_download_results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
