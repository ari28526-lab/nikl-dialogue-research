"""Build a bounded, source-bound researcher review pack; never edit corpus data."""
import argparse
import hashlib
import json
from pathlib import Path

REPORT = Path('outputs/reports/bareun32_reanalysis_plan_20260926')
OUT = Path('outputs/bareun_version_review_20261007')
CHOICES = {'pending', 'keep_current', 'prefer_previous', 'custom', 'hold'}

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def validate(review, base):
    if review.get('schema') != base['schema'] or review.get('source_sha256') != base['source_sha256']:
        raise ValueError('검토판 또는 근거 SHA가 다릅니다.')
    original = {c['id']: c for c in base['cases']}
    seen, proposals = set(), []
    for case in review['cases']:
        cid = case['id']
        if cid in seen or cid not in original:
            raise ValueError('중복 또는 알 수 없는 사례 ID')
        seen.add(cid)
        if case['evidence'] != original[cid]['evidence']:
            raise ValueError('원근거 수정 금지')
        r = case['review']
        if r['decision'] not in CHOICES or type(r['confirmed']) is not bool:
            raise ValueError('판정 형식 오류')
        if r['confirmed']:
            if r['decision'] in {'pending', 'hold'} or not all(str(r[k]).strip() for k in ('reason', 'evidence_refs', 'reviewer', 'reviewed_at')):
                raise ValueError('확정에는 판정·이유·근거·검토자·검토일이 필요합니다.')
            if r['decision'] == 'custom' and not r['proposal'].strip():
                raise ValueError('직접 수정안이 비어 있습니다.')
            if r['decision'] in {'custom', 'prefer_previous'}:
                proposals.append({'case_id': cid, 'source': case['evidence']['source'], 'evidence': case['evidence'], 'review': r})
    if seen != set(original):
        raise ValueError('사례 누락')
    return {'schema': 'bareun_review_proposals.v1', 'source_sha256': base['source_sha256'],
            'status': 'reviewed_proposals_pending_structured_application', 'corpus_modified': False,
            'proposals': proposals,
            'next_gate': '원자료 좌표와 구조를 검증한 별도 수정본 및 영향 CSV/JSON/Parquet 대조 필요'}

def build():
    OUT.mkdir(parents=True, exist_ok=True)
    source = REPORT / 'provider_comparison_20260928/share/REVIEW_DATA.json'
    d = read(source)
    review = {'schema': 'bareun_version_review.v1', 'source_sha256': digest(source),
              'cases': [{'id': c['id'], 'evidence': c, 'review': {
                  'decision': 'pending', 'proposal': '', 'proposed_group_id': '',
                  'reason': '', 'evidence_refs': '', 'reviewer': '', 'reviewed_at': '',
                  'confirmed': False}} for c in d['cases']]}
    (OUT / 'REVIEW_TEMPLATE.json').write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding='utf-8')
    sources = [source, REPORT / 'MILESTONE_MODU_COMPARISON_20260928.json',
               REPORT / 'MILESTONE_SAVED_RESPONSE_REVIEW_20260928.json',
               REPORT / 'provider_comparison_20260928/share/RESEARCHER_REVIEW_VALIDATION.json',
               REPORT / 'HISTORICAL_ANALYSES.md']
    (OUT / 'SOURCE_BINDINGS.json').write_text(json.dumps([
        {'path': p.as_posix(), 'sha256': digest(p)} for p in sources], ensure_ascii=False, indent=2), encoding='utf-8')
    html = Path('scripts/templates/bareun_version_review.html').read_text(encoding='utf-8')
    payload = json.dumps(review, ensure_ascii=False).replace('<', '\\u003c')
    (OUT / 'index.html').write_text(html.replace('__PAYLOAD__', payload), encoding='utf-8')
    print(json.dumps({'cases': len(review['cases']), 'output': str(OUT), 'corpus_modified': False}))

def build_seoul():
    dest = OUT / 'seoul'
    dest.mkdir(parents=True, exist_ok=True)
    source = REPORT / 'provider_comparison_20260928/share/SEOUL_CASES.json'
    originals = read(source)
    common = {c['id']: c for c in read(REPORT / 'provider_comparison_20260928/share/REVIEW_DATA.json')['cases']}
    cases = []
    for c in originals:
        v = c['bareun_version_comparison']
        e = {'id': c['id'] + '-VERSION', 'corpus': 'seoul', 'title': '이전→3.2 형태소: ' + c['source_utterance_text'],
             'text': c['source_utterance_text'], 'before': v['old_sequence'], 'after': v['new_sequence'],
             'observation': '형태소·품사 변화: ' + str(v['lexical_sequence_changed']) + ' / 좌표 변화: ' + str(v['coordinate_sequence_changed']) + ' / 의미 직접 비교 가능: ' + str(v['sense_comparable']),
             'source': c['utt_id'], 'basis': '저장 전수 비교 SHA: ' + v['comparison_sha256'],
             'version_note': '이전 서울 서버 버전 미확정. 정확히 고정된 3.1 실행이라고 단정하지 않음.',
             'limit': '같은 발화의 그룹 검토는 별도 GROUP 사례. 구조가 달라지면 의미번호 순번 이식 금지.',
             'comparison_axis': 'previous_to_current_morphology', 'comparison': v}
        cases.append(e)
        group = dict(common[c['id']])
        group.update(id=c['id'] + '-GROUP', title='바른→보강 그룹: ' + common[c['id']]['title'],
                     source=c['utt_id'], comparison_axis='current_bareun_to_dictionary_group',
                     basis='바른 의미번호: ' + str(c['bareun_sense_no']) + ' / target ID: ' + str(c['bareun_target_id']) + ' / 보강 상태: ' + c['dictionary_status'],
                     saved_group_evidence=c)
        cases.append(group)
    review = {'schema': 'bareun_version_review.v1', 'source_sha256': digest(source),
              'cases': [{'id': e['id'], 'evidence': e, 'review': {
                  'decision': 'pending', 'proposal': '', 'proposed_group_id': '', 'reason': '',
                  'evidence_refs': '', 'reviewer': '', 'reviewed_at': '', 'confirmed': False}} for e in cases]}
    (dest / 'REVIEW_TEMPLATE.json').write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding='utf-8')
    html = Path('scripts/templates/bareun_version_review.html').read_text(encoding='utf-8')
    html = html.replace('모두 7개 형태소 비교 사례와 서울 5개 의미 보강 사례입니다. 서울의 ‘이전/현재’ 칸은 바른 그룹/사전 보강 그룹 비교이며 3.1→3.2 비교가 아닙니다. 대표 사례로 전체 정확도를 추정하지 않습니다.',
                        '서울 5개 표적에 VERSION(이전→3.2 형태소)과 GROUP(현재 바른→보강 그룹)을 나누어 총 10개 검토 항목으로 담았습니다. GROUP에서는 첫 칸이 바른, 둘째 칸이 보강입니다. 대표 사례로 전체 정확도를 추정하지 않습니다.')
    html = html.replace("keep_current:'현재 결과 유지',prefer_previous:'이전 결과 채택 제안'", "keep_current:'둘째 결과 유지 (VERSION:3.2 / GROUP:보강)',prefer_previous:'첫째 결과 채택 제안 (VERSION:이전 / GROUP:바른)'")
    html = html.replace('__PAYLOAD__', json.dumps(review, ensure_ascii=False).replace('<', '\\u003c'))
    (dest / 'index.html').write_text(html, encoding='utf-8')
    paths = [source, REPORT / 'provider_comparison_20260928/share/REVIEW_DATA.json',
             REPORT / 'provider_comparison_20260928/share/RESEARCHER_REVIEW_VALIDATION.json',
             REPORT / 'MILESTONE_SEOUL_COMPARISON_20260928.json']
    (dest / 'SOURCE_BINDINGS.json').write_text(json.dumps([{'path': p.as_posix(), 'sha256': digest(p)} for p in paths], indent=2), encoding='utf-8')
    print(json.dumps({'seoul_targets': len(originals), 'review_items': len(cases), 'corpus_modified': False}))

if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--review', type=Path)
    p.add_argument('--output', type=Path)
    p.add_argument('--template', type=Path, default=OUT / 'REVIEW_TEMPLATE.json')
    p.add_argument('--seoul', action='store_true')
    a = p.parse_args()
    if a.review:
        result = validate(read(a.review), read(a.template))
        if not a.output:
            p.error('--output is required with --review')
        a.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        print('검토안 검증 완료. 원자료에 적용하지 않았습니다.')
    elif a.seoul:
        build_seoul()
    else:
        build()
