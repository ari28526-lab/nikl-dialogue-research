"""Preparation-only review schema and conservative cue-sharing checks."""
from pathlib import Path
import gzip
import hashlib
import html
import json

ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'outputs/reviews/automatic_realization_preparation_20261110'
OUT=ROOT/'outputs/reviews/prosody_review_criteria_20261110'
CONTRACT=ROOT/'config/prosody_review_contract.v2.json'

def cue_family(cue):
    key=cue.casefold().replace('-','_').replace('.','_')
    aliases={'f0':'F0','raw_f0':'F0','corrected_f0':'F0','simplified_f0':'F0','f0_raw':'F0','f0_corrected':'F0',
        'duration':'duration','segment_duration':'duration','syllable_duration':'duration','word_duration':'duration',
        'pause':'pause','measured_pause':'pause','vot':'VOT','closure':'closure','phonation':'phonation',
        'perception':'perception','syntax':'syntax','segmental_label':'segmental_label',
        'aligned_gap':'timing_proxy'}
    return aliases.get(key)

def cue_sharing(boundary_cues, segment_cues, *, outcome_used_for_boundary=None, independence_reviewed=False):
    """Same cue type flags potential sharing even when windows differ; audit must resolve it."""
    if outcome_used_for_boundary is True:
        return dict(status='outcome_fed_into_boundary',shared_cues=[],independent_comparison_ready=False)
    if boundary_cues is None or segment_cues is None or outcome_used_for_boundary is None:
        return dict(status='not_audited',shared_cues=None,independent_comparison_ready=False)
    b={cue_family(c) for c in boundary_cues};s={cue_family(c) for c in segment_cues}
    if None in b or None in s:
        return dict(status='unrecognized_cue_requires_review',shared_cues=None,independent_comparison_ready=False)
    if 'segmental_label' in b:
        return dict(status='outcome_fed_into_boundary',shared_cues=['segmental_label'],independent_comparison_ready=False)
    if b and b <= {'syntax','timing_proxy'}:
        return dict(status='proxy_only_not_observed_boundary',shared_cues=[],independent_comparison_ready=False)
    shared=sorted(b&s)
    if shared:return dict(status='shared_cues_require_sensitivity',shared_cues=shared,independent_comparison_ready=False)
    ready=bool(boundary_cues and segment_cues and independence_reviewed)
    return dict(status='separate_recorded_cues_reviewed' if ready else 'independence_unverified',
                shared_cues=[],independent_comparison_ready=ready)

def contour_prepared(*, scope=None, AP_region_verified=None, quality_reviewed=None,
                     syllable_count_source=None, normalization_rule_verified=None):
    return (scope=='whole_AP' and AP_region_verified is True and quality_reviewed is True
            and syllable_count_source in ('realized_audio','orthographic_separate_proxy')
            and normalization_rule_verified is True)

def empty_review(row, contract, input_sha):
    return dict(annotation_id=row['annotation_id'],revision=row['revision'],
        contract_version=contract['version'],input_sha256=input_sha,
        prepared_audio_sha256=row['prepared_model_input']['sha256'],
        prior_evidence_reference=dict(input_id=row['annotation_id'],
            syntax_field='factors.syntactic_expected',machine_prosody_field='factors.prosody_machine',
            existing_timing_field='factors.existing_acoustic_timing',
            evidence_is_not_new_judgment=True),
        boundary_observed=dict(label=None,stage='not_reviewed',region=None,coordinate_system='recording_seconds',
            used_cues=None,reviewer=None,event_id=None,hold_reasons=[]),
        tone_expected=dict(label=None,structure_source=None),
        tone_observed=dict(category=None,stage='not_reviewed',used_cues=None),
        segmental_observed=dict(automatic=None,researcher=None,used_cues=None),
        AP_context={key:None for key in contract['measurement_fields']['AP_context']},
        F0={key:None for key in contract['measurement_fields']['F0']},
        timing={key:None for key in contract['measurement_fields']['timing']},
        cue_provenance=dict(cue_windows=[],target_overlap=None,shared_evidence_ids=None,
            outcome_used_for_boundary=None,independence_reviewed=False,sensitivity_plan=None),
        cue_audit=cue_sharing(None,None),
        contact_point=None,contact_time_is_newly_estimated=False,
        prior_contact_time_available=row.get('body_contact') is not None,
        preparation_status='unfilled_addendum_not_new_annotation',entry_enabled=False)

def save(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')

def main():
    policy=json.loads((ROOT/'config/automatic_realization_execution_policy.json').read_text('utf-8'))
    assert policy['execution_allowed'] is False and policy['preprocessing_allowed'] is True
    contract=json.loads(CONTRACT.read_text('utf-8'))
    inputs=BASE/'준비입력.jsonl.gz';input_sha=hashlib.sha256(inputs.read_bytes()).hexdigest()
    with gzip.open(inputs,'rt',encoding='utf-8') as f:rows=[json.loads(s) for s in f]
    assert len(rows)==808
    assert all(r['automatic_realization'] is None and r['researcher_realization'] is None for r in rows)
    OUT.mkdir(parents=True,exist_ok=True)
    records=[empty_review(row,contract,input_sha) for row in rows]
    target=OUT/'운율검토_부가준비장부.jsonl.gz'
    # Stable compressed output keeps preparation reruns comparable.
    with target.open('wb') as raw:
        with gzip.GzipFile(fileobj=raw,mode='wb',mtime=0) as gz:
            for r in records:gz.write((json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n').encode('utf-8'))
    sections=[]
    for title,key in [('검토 순서','workflow'),('검토 기준','review_rules')]:
        sections.append('<h2>'+title+'</h2><ol>'+''.join('<li>'+html.escape(s)+'</li>' for s in contract[key])+'</ol>')
    sections.append('<h2>준비할 정보</h2><table><tr><th>층</th><th>필드</th></tr>'+''.join(
        '<tr><td>'+html.escape(k)+'</td><td>'+html.escape(' · '.join(v))+'</td></tr>' for k,v in contract['measurement_fields'].items())+'</table>')
    sections.append('<h2>준비 완료의 의미</h2>'+''.join('<p><b>'+html.escape(k)+'</b> '+html.escape(v)+'</p>' for k,v in contract['readiness'].items()))
    page='''<!doctype html><html lang="ko"><meta charset="utf-8"><title>보완 운율 검토 기준</title><style>body{max-width:980px;margin:35px auto;padding:20px;font:17px/1.8 sans-serif;color:#183247}table{border-collapse:collapse;width:100%}td,th{border:1px solid #c9d3dc;padding:10px;overflow-wrap:anywhere}h1,h2{color:#20517a}.note{background:#eef4fa;padding:16px}li{margin-bottom:8px}</style><h1>문헌 비교를 반영한 운율 검토 기준</h1><p class="note">준비 전용 · 실제 분석 대기. 808건은 기존 검증 입력에 연결한 빈 부가 양식이며 새 경계·음조·실현값은 없다. 기존 전수 초벌·연구자 판단과 이전 검증 기록은 보존한다.</p>'''+''.join(sections)+'''
<h2>판정 입력 양식</h2><p>경계·음조·표면형은 각각 출처·단서·판정자를 기록한다. 판정 수정과 불일치 조정은 기존 값을 대체하지 않는 별도 이벤트로 남긴다. 현재 실제 판단 입력은 잠금 상태다.</p><fieldset disabled><legend>실제 입력 · 시작 지시 대기</legend><label>경계 <select><option>미정</option><option>같은 AP</option><option>같은 IP 안의 AP 경계</option><option>IP 경계</option><option>IP 경계 없음·AP 미정</option></select></label><p><label>사용 단서와 시간 범위 <textarea></textarea></label></p><p><label>공유 단서·민감도 검토 <textarea></textarea></label></p><button>검토 이력 저장</button></fieldset>
<h2>파일 연결</h2><ul><li><a href="../../../config/prosody_review_contract.v2.json">상세 부가 계약</a></li><li><a href="준비검증.json">준비 검증 결과</a></li><li><a href="../automatic_realization_preparation_20261110/준비완료_검토안내.html">기존 자동 실현 준비 안내</a></li></ul><p>원유권의 측정·보정, 주현정의 구조·음조 및 전체 윤곽 분류, 이향원의 경계 단서·분절 변이는 서로 다른 층에 연결한다. 시작 지시 후 실제 자료의 품질·정확도·속도·전이 가능성을 따로 검증한다.</p></html>'''
    (OUT/'운율검토_보완기준.html').write_text(page,encoding='utf-8')
    assert hashlib.sha256(inputs.read_bytes()).hexdigest()==input_sha
    assert len({r['annotation_id'] for r in records})==808
    assert all(r['boundary_observed']['label'] is None and r['tone_observed']['category'] is None
               and r['segmental_observed']['researcher'] is None and r['contact_point'] is None for r in records)
    save(OUT/'준비검증.json',dict(status='passed_preparation_only',cases=808,
        input_sha256=input_sha,contract_sha256=hashlib.sha256(CONTRACT.read_bytes()).hexdigest(),
        sidecar_sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
        original_inputs_unchanged=True,all_new_labels_null=True,all_entries_locked=True,
        new_acoustic_measurements=0,new_inferences=0,new_realization_rates=0,
        actual_boundary_tone_and_segmental_validation='awaiting_explicit_start'))
    print(json.dumps(dict(status='passed_preparation_only',cases=808,new_labels=0)))

if __name__=='__main__':main()
