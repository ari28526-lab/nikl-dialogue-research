"""Validate preparation and write covariate-only denominator frames; no inference."""
import collections
import gzip
import hashlib
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs/reviews/automatic_realization_preparation_20261110'

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def frequency(value):
    if value is None: return '미연결'
    if value == 0: return '0·출처 점검'
    if value <= 5: return '1~5'
    if value <= 20: return '6~20'
    if value <= 100: return '21~100'
    return '101+'

def levels(row):
    f = row['factors']
    result = {k: str(f.get(k) if f.get(k) is not None else '미정')
              for k in ('scope', 'left_coda', 'right_onset', 'right_vowel', 'clause_type', 'prosody_machine')}
    result.update({k: str(f.get('speaker', {}).get(k) or '미정') for k in ('sex', 'age_decade')})
    for side in ('left', 'right'):
        morphs = f.get(side + '_covering_morphs', [])
        status = f.get(side + '_covering_morph_status')
        unique = status == 'unique' and len(morphs) == 1
        missing = '다중 해석' if len(morphs) > 1 else '미연결'
        result[side + '_POS'] = morphs[0]['pos'] if unique else missing
        result[side + '_frequency'] = frequency(morphs[0].get('count')) if unique else missing
    return result

def main():
    inputs = OUT / '준비입력.jsonl.gz'
    routes_path = OUT / '접점미정_634_처리경로.jsonl.gz'
    with gzip.open(inputs, 'rt', encoding='utf-8') as f: rows = [json.loads(s) for s in f]
    with gzip.open(routes_path, 'rt', encoding='utf-8') as f: routes = [json.loads(s) for s in f]
    policy = read(ROOT / 'config/automatic_realization_execution_policy.json')
    protocol = read(ROOT / 'config/automatic_realization_readiness_protocol.v1.json')
    report = read(OUT / 'contact_route_preparation.json')
    assert policy['execution_allowed'] is False
    assert digest(inputs) == report['input_sha256']
    assert digest(routes_path) == report['routes_sha256']
    missing_ids = {r['annotation_id'] for r in rows if r.get('body_contact') is None}
    assert len(missing_ids) == 634 and len(routes) == 634
    assert {r['annotation_id'] for r in routes} == missing_ids
    by_id = {r['annotation_id']: r for r in rows}
    for r in rows:
        assert r['automatic_realization'] is None and r['researcher_realization'] is None
    for r in routes:
        assert r['exact_contact'] is None and r['automatic_realization'] is None
        assert r['localization_executed'] is False
        lo, hi = r['context']['window']
        assert 0 <= lo < hi <= by_id[r['annotation_id']]['prepared_model_input']['duration_seconds'] + .01
    cells = {}
    base_counts = collections.Counter((r['corpus'], r['kind']) for r in rows)
    for r in rows:
        for factor, level in levels(r).items():
            key = (r['corpus'], r['kind'], factor, level)
            c = cells.setdefault(key, dict(candidate_n=0, existing_contact_n=0,
                missing_contact_n=0, prepared_audio_n=0, raw_eligibility_tags=collections.Counter(),
                speaker_ids=set(), form_POS_types=set()))
            c['candidate_n'] += 1
            c['existing_contact_n'] += int(r.get('body_contact') is not None)
            c['missing_contact_n'] += int(r.get('body_contact') is None)
            c['prepared_audio_n'] += int(r['prepared_model_input']['status'] == 'prepared')
            c['raw_eligibility_tags'][r['eligibility']] += 1
            sp = r['factors'].get('speaker', {}).get('speaker_id')
            if sp: c['speaker_ids'].add((r['source'] if r['corpus'] == 'modu' else 'seoul', sp))
            for side in ('left', 'right'):
                for m in r['factors'].get(side + '_covering_morphs', []):
                    c['form_POS_types'].add((m['form'], m['pos']))
    frame = []
    totals = collections.Counter()
    for (corpus, kind, factor, level), c in sorted(cells.items()):
        c['speaker_id_count'] = len(c.pop('speaker_ids'))
        c['form_POS_type_count'] = len(c.pop('form_POS_types'))
        c.update(eligibility_clear_n=None, eligibility_unknown_n=None, excluded_n=None,
                 primary_assessed_n=None, primary_unresolved_n=None, outcomes=None, rate=None)
        frame.append(dict(corpus=corpus, kind=kind, factor=factor, level=level, **c))
        totals[(corpus, kind, factor)] += c['candidate_n']
        assert c['candidate_n'] == c['existing_contact_n'] + c['missing_contact_n']
    assert all(n == base_counts[(corpus, kind)] for (corpus, kind, factor), n in totals.items())
    save(OUT / 'factor_denominator_preparation.json', dict(status='covariate_counts_only_no_outcomes',
        sample_scope='808 validation cases; not population estimates',
        eligibility_note='machine_environment_candidate is not a confirmed clear eligibility decision; final eligibility fields remain null',
        speaker_note='Modu source-scoped IDs; counts are not verified distinct physical persons',
        type_note='surface form+POS types, not disambiguated lexemes; overlapping candidates preserved', cells=frame))
    page = '''<!doctype html><html lang="ko"><meta charset="utf-8"><title>자동 실현 분석 준비</title>
<style>body{max-width:940px;margin:40px auto;font:17px/1.75 sans-serif;padding:0 20px}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:8px}strong{color:#254f85}</style>
<h1>자동 실현 분석 준비 완료 · 실행 대기</h1>
<p>검증용 입력 808건, 준비 음성 780개. 접점 시각이 없는 634건은 <strong>단어 구간 활용 447건 / 발화 전체 탐색 187건</strong>으로 경로를 배정했다. 접점 시각이나 실현값을 새로 추정하지 않았다.</p>
<h2>접점 시각 미정 대응</h2><p>기존 단어 구간은 탐색 범위다. 표적 밖 양쪽 문맥을 독립 phone 열에 대응하여 유일한 표적 영역을 찾는다. 반복 문맥·범위 이탈·낮은 지지 점수는 미정으로 남긴다. 글자 비례 시각과 MFA 발음 라벨은 실현 판정에 사용하지 않는다. 연속 비음·유음은 분리 불가능한 한 점을 강제하지 않고 영역으로 기록한다.</p>
<h2>요인별 분모</h2><p>전체 후보 = 적격 명확 + 적격 미정 + 제외. 적격 명확 = 자동 판정 가능 + 판정 미정. 판정 가능 분모는 모든 표면형 범주의 합이다. 미정을 비실현으로 세지 않는다. 각 요인의 결측·다중 해석은 별도 수준으로 보존한다. 분모가 0이면 비율도 계산 불가다.</p>
<p>서울/모두, 전사 대조/모델 추정, 어절 내외, 엄격/확장 기준을 분리한다. 808건은 검증용 표본이며 모집단 실현률을 뜻하지 않는다. 기존 환경 후보 태그도 확정 적격 판정으로 승격하지 않았다.</p>
<h2>품질·신뢰도 운영 초안</h2><p>음성 식별·시간 좌표, 유일한 phone/음성 전사 대응, 유효 범위를 필수로 확인한다. 모델 지지 점수 기본값 0.6, 민감도 0.5/0.6/0.7, 대안 위치 점수 차 기본값 0.1을 준비했다. 이는 보정된 정답 확률이 아니다. 합성 흐름 시험만 완료했으며 실제 음성 성능은 시작 지시 후 서울 전사 대비 표본에서 검증한다.</p>
<p>판정 가능 수 20 미만, 화자 ID 5 미만, 형태 표면형+품사 유형 5 미만에는 표시 경고를 둔다. 이 기준을 넘는다고 통계적으로 충분하다는 뜻은 아니다. 모두 화자 ID는 자료별 범위이며 실제 사람 수와 동일하다고 가정하지 않는다.</p>
<h2>준비 파일</h2><ul><li><a href="factor_denominator_preparation.json">요인별 후보 분모 틀과 연결 현황</a></li><li><a href="contact_route_preparation.json">634건 경로 집계</a></li><li><a href="../../../config/automatic_realization_readiness_protocol.v1.json">상세 처리·분모·품질 계약</a></li><li><a href="readiness_validation.json">준비 검증 결과</a></li></ul>
<h2>추가 준비 · 2026-11-10</h2><p>점수 계산·CTC 경로 합산·현상별 후보 틀, 위치와 범주 모호성 보류, 트랜잭션 재개·중복 차단·연구자 판단 보호, 음성 예외·누락 편향·내보내기 양식을 마련했다. 실제 추론 없이 합성·제어 흐름 시험으로 확인했다.</p>
<p>기준 조정용 570건 / 평가용 238건. 원녹음과 현재 확인 가능한 화자 ID의 중복은 0이다. 형태 표면형+품사 117종은 양쪽에 남아 있어 어휘 독립 평가가 아니다. 모두 source 간 동일 인물 여부는 미확인이다. 이 표본의 작은 현상별 셀을 충분한 정확도 검증으로 간주하지 않는다.</p>
<ul><li><a href="눈가림_검토준비.html">눈가림 검토 화면 · 실제 판단 잠금 / 가상 이력 시험</a></li><li><a href="validation_partition_audit.json">분할·중복·현상별 크기 감사</a></li><li><a href="additional_readiness_signoff.json">추가 준비 검증·한계·파일 해시</a></li><li><a href="../../../config/automatic_realization_offline_contract.v1.json">추가 점수·예외·검증·재개 명세</a></li></ul>
<p><strong>실제 모델 추론·새 실현값·새 실현 비율 집계는 시작 지시 전까지 실행하지 않는다.</strong> 실제 모델 로딩·추론 성능·처리 속도·음향 품질 검증은 아직 수행하지 않았다. 브라우저의 실제 음성 재생은 DOM 시험과 별개로 사용자 환경에서 확인해야 한다. 3.2 이동은 별도 승인된 작업으로 계속한다.</p></html>'''
    (OUT / '준비완료_검토안내.html').write_text(page, encoding='utf-8')
    save(OUT / 'readiness_validation.json', dict(status='passed_preparation_only', cases=len(rows),
        missing_contact_routes=len(routes), factor_cells=len(frame), all_factor_partitions_passed=True,
        input_sha256=digest(inputs), routes_sha256=digest(routes_path),
        protocol_sha256=digest(ROOT / 'config/automatic_realization_readiness_protocol.v1.json'),
        no_new_contact_times=True, outcomes_remain_null=True, execution_allowed=False,
        empirical_model_validation='not_run_awaiting_explicit_start'))
    print(json.dumps(dict(status='passed_preparation_only', cases=len(rows), routes=len(routes), factor_cells=len(frame))))

if __name__ == '__main__': main()
