"""Validate and record the small, source-grounded research writing handoff."""
from pathlib import Path
import hashlib
import json
import re

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs/research_tool_handoff_20260914'
MAIN = OUT / '국어정보학_지원_연구내용_20260914.md'
PROMPT = OUT / '국어정보학_지원_다른도구용_요청문_20260914.txt'
text = MAIN.read_text(encoding='utf-8')
source_rows = re.findall(r'^\| (S\d{2}) \| ([^|]+) \| `([^`]+)` \|$', text, re.M)
assert len(source_rows) == 12
sources = []
for ident, role, relative in source_rows:
    p = ROOT / relative
    b = p.read_bytes()
    sources.append({'id': ident, 'role': role.strip(), 'repository_relative_path': relative,
                    'bytes': len(b), 'sha256': hashlib.sha256(b).hexdigest(),
                    'source_file_included_in_delivery': False})

def year_rows(value):
    return [[int(n.strip().replace(',', '')) for n in line.strip('|').split('|')]
            for line in value.splitlines() if re.match(r'^\| 202[0-5] \|', line)]

published = year_rows(text)
original = year_rows((ROOT / sources[2]['repository_relative_path']).read_text(encoding='utf-8-sig'))
assert len(published) == len(original) == 6
for display, source in zip(published, original):
    assert display == source[:3] + [sum(source[3:])]
assert sum(r[1] for r in published) == 5103356
assert sum(r[2] for r in published) == 4286046
assert sum(r[3] for r in published) == 817310

completion_path = 'outputs/reports/native_frequency_20260912/COMPLETION_EVIDENCE_20260913.json'
seoul_path = 'outputs/reports/native_frequency_20260912/SEOUL_V2_DELIVERY_VALIDATION.json'
handoff_path = 'outputs/reports/f_research_handoff_20260914/FINAL.json'
completion = json.loads((ROOT / completion_path).read_text(encoding='utf-8-sig'))
seoul = json.loads((ROOT / seoul_path).read_text(encoding='utf-8-sig'))
handoff = json.loads((ROOT / handoff_path).read_text(encoding='utf-8-sig'))
assert completion['passed'] and completion['export_pairs'] == 142
assert seoul['passed'] and seoul['final']['assigned_morph_occurrences'] == 198900
assert seoul['final']['unresolved_morph_occurrences'] == 202059
assert seoul['final']['human_verified'] is False
assert handoff['status'] == 'copied_sha_verified'
assert handoff['active_morphology']['with_sense'] is False
assert sum([70257, 43387, 85256, 33353, 890, 157928, 9888]) == 400959
assert 70257 + 43387 + 85256 == 198900
assert sum([655, 1144, 3912, 168435, 128142]) == 302288
assert 4466844 + 550656 == 5017500
assert round(4466844 / 5017500 * 100, 2) == 89.03

seoul_report = (ROOT / sources[7]['repository_relative_path']).read_text(encoding='utf-8-sig')
for number in ['301780', '301779', '596309', '596307', '596308', '56331', '56332']:
    assert number in seoul_report and number in text
assert 1013 + 444 + 44 == 1501
assert 421 + 111 + 26 + 12 == 570
assert 275 + 70 + 121 == 466

delivered = []
for p in [MAIN, PROMPT]:
    b = p.read_bytes()
    content = b.decode('utf-8')
    assert not re.search(r'[A-Za-z]:[\\/]|ns:\d+|id:cKn|https?://', content)
    assert '\ufffd' not in content
    delivered.append({'name': p.name, 'bytes': len(b), 'sha256': hashlib.sha256(b).hexdigest()})

evidence = []
for rel in [completion_path, seoul_path, handoff_path]:
    b = (ROOT / rel).read_bytes()
    evidence.append({'repository_relative_path': rel, 'sha256': hashlib.sha256(b).hexdigest(),
                     'bytes': len(b), 'source_file_included_in_delivery': False})
manifest = {'schema': 'research_writing_handoff.v1', 'prepared_on': '2026-09-14',
            'purpose': '국어정보학 지원을 위한 다른 도구의 연구 이해 및 작성 지원',
            'entry_file': MAIN.name, 'prompt_file': PROMPT.name,
            'source_verification': '저장소 보고서 및 작은 완료 검증 JSON 대조. 원자료 재분석과 대형 DB 재감사는 아님.',
            'validation': {'passed': True, 'source_count': 12, 'alignment_year_rows_matched': 6,
                           'frequency_completion_receipt_checked': True, 'seoul_v2_receipt_checked': True,
                           'active_morphology_with_sense': False, 'new_api_calls': 0,
                           'semantic_accuracy_evaluated': False, 'raw_corpus_included': False,
                           'github_published': False},
            'files': delivered, 'sources': sources, 'additional_evidence': evidence,
            'limitations': ['원 근거 파일은 포함하지 않고 위치와 SHA만 제공함',
                           '원자료 이용권한이나 공개 재배포권을 부여하지 않음',
                           '별도 개인 복구 백업의 완료를 의미하지 않음']}
target = OUT / '국어정보학_지원_출처목록_20260914.json'
target.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps({'validation': 'passed', 'files': [{'name': p.name, 'bytes': p.stat().st_size}
                   for p in [MAIN, PROMPT, target]]}, ensure_ascii=True))
