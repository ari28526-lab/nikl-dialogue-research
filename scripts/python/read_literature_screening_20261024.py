"""Generate a compact, page-addressable review queue from cached holdings."""
import hashlib,json,os,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; W=ROOT/'work/literature_seoul_modu_20261024'; DB=Path(os.environ['USERPROFILE'])/'Dropbox'
base=DB/'000_강의/CNU_phonology seminar/2021년 2학기_CNU_응용음운론_corpus phonology'
paths=list((ROOT/'00_참고문헌').rglob('*.pdf'))+list((base/'리딩/코퍼스논문').rglob('*.pdf'))+list((base/'week7_논문발표').rglob('*.pdf'))
rows={}
for p in paths:
    try:
        with p.open('rb') as f:h=hashlib.file_digest(f,'sha256').hexdigest()
        c=W/'texts'/f'{h}.json'
        if not c.exists():continue
        if h in rows:rows[h]['sources'].append(str(p));continue
        d=json.loads(c.read_text(encoding='utf-8')); pages=d['pages']; body='\n'.join(pages[:max(2,int(len(pages)*.70))])
        hits={k:len(re.findall(v,body,re.I)) for k,v in {'서울':r'Seoul\s+Corpus|서울\s*코퍼스|Korean\s+Corpus\s+of\s+Spontaneous','모두':r'모두의\s*말뭉치|NIKL.{0,30}Dialogue|일상\s*대화\s*(?:음성)?\s*말뭉치','기타':r'Buckeye|벅아이|세종\s*말뭉치|Sejong\s+Corpus|TalkBank|CHILDES|Ko\s+Corpus|낭독체|Reading.Style'}.items()}
        if not any(hits.values()):continue
        rows[h]={'sha':h,'filename':p.name,'sources':[str(p)],'hits':hits,'pages':len(pages),'opening':'\n'.join(pages[:3])[:4300],'cache':str(c)}
    except Exception:pass
(W/'screening_queue.json').write_text(json.dumps(list(rows.values()),ensure_ascii=False,indent=2),encoding='utf-8')
for i,r in enumerate(rows.values()):print(json.dumps({'i':i,'sha':r['sha'][:12],'filename':r['filename'],'hits':r['hits']},ensure_ascii=False))
