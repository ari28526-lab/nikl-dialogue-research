"""Inventory owned PDFs for Readray, without modifying or uploading originals."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / '00_참고문헌'
OUT = ROOT / 'outputs/readray_morphophonology_20261101'


def topic(path):
    s = str(path).lower()
    if any(x in s for x in ['cv_', 'cv chloe', 'lily요약', 'google gemini', '기타_temp']):
        return None, 'identity_or_derived_material_review'
    top = path.parts[0]
    if top.startswith(('_', '.', '00_모두', '0000_형태론세미나수업', '05_')) or top == '심리언어학':
        return None, 'outside_initial_scope'
    if any(x in s for x in ['toolkit for acoustic', 'besra speech', 'crisperwhisper']):
        return None, 'outside_initial_scope'
    if any(x in s for x in ['paradigm', '패러다임', 'conservat', 'z_inkelas']):
        return '이론_패러다임·형태구조', 'folder_or_title'
    if any(x in s for x in ['w10_', '01_빈도', '04_일반참고', 'learning', '학습', 'exception', 'frequency', 'examplar', 'jaroz', 'alderete']):
        return '이론_빈도·예외성·학습', 'folder_or_title'
    if any(x in s for x in ['03_운율', 'accentual', 'prosod', 'intonation', '00_05_jun']):
        return '이론_운율·초점·음성변이', 'folder_or_title'
    if any(x in s for x in ['최적성', 'optimality', 'maxent', '최대엔트로피', 'ot_issue', 'ot_perspective', 'w13_', 'tilsen']):
        return '이론_최적성이론·MaxEnt', 'folder_or_title'
    if any(x in s for x in ['02_형태음운', 'w5_형태_', '00_10_', 'morphological structure', 'phonetic realisation in english compound']):
        return '이론_형태음운·형태음성 인터페이스', 'folder_or_title'
    if any(x in s for x in ['ㄴ삽입', 'n-insertion', 'n-epenthesis', 'korean n']):
        return '현상_ㄴ삽입', 'folder_or_title'
    if any(x in s for x in ['사잇소리', 'sai-siot', 'compound tensification']):
        return '현상_사잇소리·합성어 경음화', 'folder_or_title'
    if '모음조화' in s:
        return '현상_모음조화', 'folder_or_title'
    if any(x in s for x in ['w11_', '유음화', '유음의_비음화']):
        return '현상_유음화·비음화', 'folder_or_title'
    if '자음군단순화' in s:
        return '현상_자음군단순화', 'folder_or_title'
    if '모음충돌회피' in s:
        return '현상_모음충돌회피', 'folder_or_title'
    if any(x in s for x in ['06_원문반입', 'post-obstruent', 'nasali', 'manner+assimilation']):
        return '현상_저해음뒤 비음화·경음화', 'folder_or_title_needs_cover_check'
    if '다른언어변이' in s:
        return '이론_타언어변이·비교', 'folder_or_title'
    return '이론_일반음운·변이', 'provisional_needs_cover_check'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    # Prefer curated descriptive filenames over the older seminar-named copies.
    files = sorted(SOURCE.rglob('*.pdf'), key=lambda p: (
        '0000_형태론세미나' in str(p), len(str(p)), str(p)))
    rows, seen = [], {}
    for p in files:
        rel = p.relative_to(SOURCE)
        dest, basis = topic(rel)
        with p.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        state, duplicate = ('candidate' if dest else 'held'), ''
        if dest:
            if digest in seen:
                state, duplicate = 'local_byte_identical_copy', seen[digest]
            else:
                seen[digest] = str(Path('00_참고문헌') / rel)
        rows.append(dict(relative_path=str(Path('00_참고문헌') / rel), name=p.name,
                         bytes=p.stat().st_size, sha256=digest, selection=state,
                         topic=dest or '', classification_basis=basis,
                         identical_to=duplicate, readray_state='not_uploaded'))
    (OUT / 'upload_candidates.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
    with (OUT / 'upload_candidates.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps({'states': dict(Counter(r['selection'] for r in rows)),
                      'topics': dict(Counter(r['topic'] for r in rows if r['selection'] == 'candidate')),
                      'uploaded': 0}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
