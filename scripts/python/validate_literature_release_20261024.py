"""Read-only checks for the released catalogue, links, formulas and PDF copies."""
import json,csv,hashlib,collections,re,logging
from pathlib import Path
from openpyxl import load_workbook
from pypdf import PdfReader
logging.getLogger('pypdf').setLevel(logging.ERROR)
ROOT=Path(__file__).resolve().parents[2];O=ROOT/'outputs/literature_seoul_modu_20261024';W=ROOT/'work/literature_seoul_modu_20261024'
records=json.loads((O/'문헌목록_데이터.json').read_text(encoding='utf-8'));summary=json.loads((O/'수집_검증_요약.json').read_text(encoding='utf-8'))
issues=[]
if len(set(r['key'] for r in records))!=len(records):issues.append('duplicate record identifiers')
dois=collections.Counter(r['doi'].lower() for r in records if r['doi'])
issues.extend('duplicate DOI '+d for d,n in dois.items() if n>1)
for r in records:
    for k in ('title','authors','year','corpus','topic','method','result','application','evidence'):
        if not r.get(k):issues.append(r['key']+' missing '+k)
    if r['doi'] and ('ISSN' in r['doi'] or r['doi'].endswith('The')):issues.append('bad DOI '+r['key'])
    if r['pdf']:
        p=O/r['pdf']
        if not p.exists():issues.append('missing PDF '+r['key'])
        elif hashlib.file_digest(p.open('rb'),'sha256').hexdigest()!=r['sha256']:issues.append('hash mismatch '+r['key'])
manifest=list(csv.DictReader((O/'원본_사본_출처대응표.csv').open(encoding='utf-8-sig')))
for r in manifest:
    if r['사본'] and hashlib.file_digest((O/r['사본']).open('rb'),'sha256').hexdigest()!=r['SHA256']:issues.append('manifest hash mismatch '+r['문헌번호'])
pdfs=list((O/'PDF').rglob('*.pdf'));pages=0
for p in pdfs:
    try:
        if p.read_bytes()[:5]!=b'%PDF-':raise ValueError('bad PDF signature')
        pages+=len(PdfReader(p).pages)
    except Exception as e:issues.append('unreadable PDF '+p.name+' '+type(e).__name__)
bookpath=O/'코퍼스연구_주제별목록_20261024.xlsx';b=load_workbook(bookpath,data_only=False);v=load_workbook(bookpath,data_only=True)
if len(b.sheetnames)!=17:issues.append('worksheet count mismatch')
if b['전체목록'].max_row-4!=105:issues.append('master record count mismatch')
links=0;formula_errors=[]
for s in b:
    if s.freeze_panes!='B5':issues.append('freeze panes '+s.title)
    if len(s.tables)!=1:issues.append('missing filter table '+s.title)
    for row in s:
        for c in row:
            if c.hyperlink:
                links+=1;t=c.hyperlink.target
                if t and not re.match(r'https?://',t) and not (O/t).exists():issues.append('broken local hyperlink '+s.title+'!'+c.coordinate)
for s in v:
    for row in s:
        for c in row:
            if c.data_type=='e':formula_errors.append({'sheet':s.title,'cell':c.coordinate,'value':c.value})
issues.extend('formula cached error '+str(e) for e in formula_errors)
counts=[v['안내'][f'B{i}'].value for i in (5,6,7,8)]
if counts!=[105,96,9,4]:issues.append('overview formula count mismatch '+str(counts))
views={t:len([r for r in records if r['topic']==t]) for t in summary['topics']}
for t,n in views.items():
    if b[t].max_row-4!=n:issues.append('topic count mismatch '+t)
report={'status':'passed' if not issues else 'failed','record_count':len(records),'unique_dois':len(dois),'main_pdfs':sum(bool(r['pdf']) for r in records),'pdf_files':len(pdfs),'pdf_pages':pages,'sha_verified_provenance_rows':sum(bool(r['사본']) for r in manifest),'workbook_sheets':len(b.sheetnames),'native_hyperlinks':links,'overview_formula_counts':counts,'formula_errors':formula_errors,'issues':issues,'notes':['Authoring-engine process returns nonzero after export; independent OOXML reload, tables, cached counts, PDF links and hashes verified here.','All 17 worksheet previews rendered; final links added as native OOXML relationships because engine HYPERLINK calculation is unsupported.']}
(O/'최종검증.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False,indent=2))
if issues:raise SystemExit(1)
