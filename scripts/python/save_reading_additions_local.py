"""Materialize authorized literature copies and verify source hashes."""
from pathlib import Path
import json,shutil,hashlib,csv
root=Path.cwd();base=root/'outputs/readray_morphophonology_20261101/dropbox_additions'
plan=json.loads((base/'addition_plan.json').read_text(encoding='utf-8'))
receipts=[]
for r in plan:
    src=root/r['local_path'];dst=root/r['relative_path'];dst.parent.mkdir(parents=True,exist_ok=True)
    if dst.exists():
        assert hashlib.sha256(dst.read_bytes()).hexdigest()==r['sha256'], 'Destination conflict'
    else:shutil.copyfile('\\\\?\\'+str(src.resolve()),'\\\\?\\'+str(dst.resolve()))
    assert hashlib.sha256(dst.read_bytes()).hexdigest()==r['sha256']
    receipts.append({'relative_path':r['relative_path'],'sha256':r['sha256'],'verified':True})
(base/'local_copy_receipts.json').write_text(json.dumps(receipts,ensure_ascii=False,indent=2),encoding='utf-8')
# Append only the new bibliographic index section; do not rewrite historical records.
index=root/'00_참고문헌/서지정보_정리.md'
text=index.read_text(encoding='utf-8')
marker='## 2026-11-01 읽기 대기 폴더에서 선별 추가'
if marker not in text:
    text+='\n\n'+marker+'\n\n원본 보존·복사본 정리. 표지·초록 및 기존 서지 장부와 대조한 연구 관련 자료이며, 전수 본문 검토는 아니다. 같은 연구의 논문·학위논문은 관련 판본으로 구별하고, 기존 논문의 발표 포스터는 제외했다.\n\n| 파일 | 주제 | 관련성·판본 확인 |\n|---|---|---|\n'
    text+='\n'.join('| '+r['new_name']+' | '+r['topic']+' | '+r['reason']+' |' for r in plan)+'\n'
    index.write_text(text,encoding='utf-8')
print(json.dumps({'copies':len(receipts),'hash_verified':len(receipts)}))
