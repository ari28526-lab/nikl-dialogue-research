"""Outcome-free split, review, and audit preparation. No model inference."""
from collections import Counter, defaultdict
import gzip
import html
import json
from pathlib import Path
from automatic_realization_offline import fingerprint

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'outputs/reviews/automatic_realization_preparation_20261110'

def save(name,value):
    (OUT/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')

def groups(rows, lexical=False):
    parent=list(range(len(rows)));seen={}
    def find(i):
        while parent[i]!=i:
            parent[i]=parent[parent[i]];i=parent[i]
        return i
    for i,r in enumerate(rows):
        speaker=r['factors'].get('speaker',{}).get('speaker_id')
        keys=[('source',r['corpus'],r['source'])]
        keys.append(('recording_path',str(Path(r['audio']['path'])).casefold()))
        if r['audio'].get('recording_fingerprint'):
            keys.append(('recording_fingerprint',fingerprint(r['audio']['recording_fingerprint'])))
        if speaker:keys.append(('speaker',r['corpus'],r['source'] if r['corpus']=='modu' else '',speaker))
        if lexical:
            for side in ('left','right'):
                for m in r['factors'].get(side+'_covering_morphs',[]):keys.append(('formPOS',r['corpus'],m['form'],m['pos']))
        for key in keys:
            if key in seen:parent[find(i)]=find(seen[key])
            else:seen[key]=i
    result=defaultdict(list)
    for i in range(len(rows)):result[find(i)].append(i)
    return sorted(result.values(),key=lambda indices:fingerprint(sorted(str(rows[i]['annotation_id']) for i in indices)))

def build_split(rows):
    components=groups(rows);assignment={};covered=Counter()
    # Deterministic component allocation near 70/30, with per-corpus strata.
    for corpus in sorted({r['corpus'] for r in rows}):
        cs=[c for c in components if rows[c[0]]['corpus']==corpus]
        n=sum(len(c) for c in cs);cal=0
        for j,c in enumerate(sorted(cs,key=lambda c:(-len(c),fingerprint(c)))):
            side='calibration' if cal<.7*n else 'evaluation'
            if len(cs)>1 and j==len(cs)-1 and covered[corpus,'evaluation']==0:side='evaluation'
            for i in c:assignment[i]=side
            if side=='calibration':cal+=len(c)
            covered[corpus,side]+=len(c)
    def keys(side,kind):
        result=set()
        for i,r in enumerate(rows):
            if assignment[i]!=side:continue
            if kind=='source':result.add((r['corpus'],r['source']))
            elif kind=='recording':result.add(str(Path(r['audio']['path'])).casefold())
            elif kind=='speaker':
                sp=r['factors'].get('speaker',{}).get('speaker_id')
                if sp:result.add((r['corpus'],r['source'] if r['corpus']=='modu' else '',sp))
            else:
                for s in ('left','right'):
                    for m in r['factors'].get(s+'_covering_morphs',[]):result.add((r['corpus'],m['form'],m['pos']))
        return result
    overlap={k:len(keys('calibration',k)&keys('evaluation',k)) for k in ('source','recording','speaker','formPOS')}
    assert overlap['source']==overlap['recording']==overlap['speaker']==0
    by_lex=groups(rows,lexical=True)
    training_forms=keys('calibration','formPOS')
    split=[dict(annotation_id=r['annotation_id'],corpus=r['corpus'],year=r['year'],kind=r['kind'],
                partition=assignment[i],component=fingerprint(sorted(str(rows[j]['annotation_id']) for j in next(c for c in components if i in c)))[:16],
                form_POS_seen_in_calibration={side:any((r['corpus'],m['form'],m['pos']) in training_forms for m in r['factors'].get(side+'_covering_morphs',[])) for side in ('left','right')},
                prediction=None,reference_label=None) for i,r in enumerate(rows)]
    report=dict(status='input_partition_only_no_evaluation',seed='stable_sha256_v1',components=len(components),
        counts=[dict(corpus=c,partition=s,n=n) for (c,s),n in sorted(covered.items())],
        primary_overlap_counts=overlap,
        fully_lexically_connected_components=len(by_lex),
        largest_full_component_cases=max(map(len,by_lex)),
        lexical_independence_claimed=overlap['formPOS']==0,
        limitation='Modu IDs are source-scoped; cross-source same-person overlap remains unverified. Frequent forms may prevent full lexical disjointness.',
        coverage=[dict(corpus=c,kind=k,partition=s,n=n) for (c,k,s),n in sorted(Counter((r['corpus'],r['kind'],assignment[i]) for i,r in enumerate(rows)).items())],
        evaluation_access='labels and predictions absent; no empirical performance calculated')
    return split,report

def main():
    import hashlib
    inputs=OUT/'준비입력.jsonl.gz';before=hashlib.sha256(inputs.read_bytes()).hexdigest()
    with gzip.open(inputs,'rt',encoding='utf-8') as f:rows=[json.loads(s) for s in f]
    with gzip.open(OUT/'접점미정_634_처리경로.jsonl.gz','rt',encoding='utf-8') as f:routes={r['annotation_id']:r for r in map(json.loads,f)}
    policy=json.loads((ROOT/'config/automatic_realization_execution_policy.json').read_text('utf-8'))
    assert policy['execution_allowed'] is False
    assert all(r['automatic_realization'] is None and r['researcher_realization'] is None for r in rows)
    split,report=build_split(rows)
    save('validation_partition.json',dict(scope='808 validation cases only',input_sha256=before,records=split))
    save('validation_partition_audit.json',report)
    flags=[];blind=[];scope=[]
    for r in rows:
        aid=r['annotation_id'];route=routes.get(aid);audio=r['prepared_model_input']
        # Acoustic quality must not be inferred from absence of an existing hold.
        flags.append(dict(annotation_id=aid,existing_holds=r['holds'],
            silence=None,overlap=None,noise=None,truncated=None,channel_problem=None,
            repeated_context=None,merged_segment=None,recovered_audio=None,
            acoustic_checks_status='not_run',audio_sha256=audio['sha256'],original_audio=r['audio'],
            source_fingerprint=audio.get('source_fingerprint'),recovery_provenance_status='not_yet_classified_for_model'))
        region=route['context']['window'] if route else None
        blind.append(dict(case_id=aid,utterance_key=fingerprint([r['corpus'],r['source'],r['uid']])[:20],
            audio_uri=Path(audio['path']).as_uri(),context=r['text_reference'],left_char=r['a'],right_char=r['b'],
            context_window=region,window_is_exact_contact=False,
            judgments=[],adjudication_events=[],entry_enabled=False))
        scope.append(dict(annotation_id=aid,revision=r['revision'],corpus=r['corpus'],source=r['source'],uid=r['uid'],
                          prepared_audio_sha=audio['sha256'],route=route['route'] if route else 'existing_time_reference_requires_validation'))
    save('acoustic_exception_checklist.json',dict(status='flags_unmeasured_not_clean',records=flags))
    save('blind_review_inputs.json',dict(status='read_only_until_start',records=blind))
    save('validation_scope_manifest.json',dict(scope='808_validation_only_not_full_population',input_sha256=before,
        model_resolution='outputs/reviews/automatic_realization_trends_20261110/model_resolution.json',
        full_population_execution_manifest=None,records=scope))
    save('review_and_export_schema.json',dict(
        machine_fields=['case_id','cache_key','model_sha','rules_sha','method','region','coordinate_transform','phone_evidence','support_score','location_margin','class_margin','hold_reasons','automatic_outcome'],
        human_event_fields=['event_id','case_id','reviewer_pseudonym','timestamp','surface_category','contact_consonant_observation','new_segment_status','unresolved_reason','comment','supersedes_event_id'],
        adjudication='append event referencing independent original judgments; never replace them',
        blind_hidden_fields=['prediction','model_score','factor_group','calibration_or_evaluation'],
        export='separate machine records and append-only human events; join only by stable case_id',
        metrics_template=['corpus','year','kind','factor','level','route','method','threshold','candidate_n','clear_n','assessed_n','unresolved_n','excluded_n','assessable_fraction','judgment_task','assessed_per_candidate','assessed_per_eligible','outcome_counts','strict_rate','expanded_rate','missingness_lower','missingness_upper','hold_reason_counts','speaker_id_count','form_POS_type_count'],
        no_actual_metrics_computed=True))
    data=json.dumps(blind,ensure_ascii=False).replace('<','\\u003c')
    page='''<!doctype html><html lang="ko"><meta charset="utf-8"><title>눈가림 검토 준비</title>
<style>body{max-width:920px;margin:32px auto;font:17px/1.7 sans-serif;padding:18px}button,select,textarea{font:inherit;margin:8px}audio{width:100%}pre{white-space:pre-wrap}.note{background:#edf3fc;padding:14px}</style>
<h1>눈가림 검토 준비 화면</h1><p class="note">808건 검증용 입력. 실제 분석·판정 입력은 시작 지시 전까지 잠겨 있습니다. 자동 예측·점수·요인 그룹·평가 분할은 표시하지 않습니다. 문맥 범위는 접점 시각이 아닙니다.</p>
<label>사례 <select id="cases"></select></label><div id="context"></div><audio id="audio" controls preload="none"></audio><pre id="region"></pre>
<fieldset disabled><legend>실제 판단 입력 · 실행 대기</legend><select><option>표면형 / 다른 표면형 / 판정 불가</option></select><textarea placeholder="근거와 보류 사유"></textarea><button>판단 이력 저장</button></fieldset>
<h2>가상 사례로 이력 기능 시험</h2><p>아래 버튼은 실제 자료와 연결되지 않은 DEMO 사례만 처리합니다.</p><button id="demo">가상 판단 이벤트 추가</button><button id="export">가상 이력 내보내기</button><pre id="events"></pre>
<script>const records=DATA; const select=document.getElementById('cases');
records.forEach((r,i)=>{const o=document.createElement('option');o.value=i;o.textContent=String(r.case_id);select.appendChild(o)});
function render(){const r=records[Number(select.value)||0];document.getElementById('context').textContent=r.context;document.getElementById('audio').src=r.audio_uri;document.getElementById('region').textContent='문맥 탐색 범위(초): '+JSON.stringify(r.context_window)+' / 정확 접점 아님'}
select.onchange=render;render();const demoEvents=[];
document.getElementById('demo').onclick=()=>{demoEvents.push({event_id:'demo-'+(demoEvents.length+1),case_id:'DEMO_ONLY',surface_category:'synthetic',timestamp:new Date().toISOString(),supersedes_event_id:null});document.getElementById('events').textContent=JSON.stringify(demoEvents,null,2)};
document.getElementById('export').onclick=()=>{const u=URL.createObjectURL(new Blob([JSON.stringify({demo_only:true,events:demoEvents},null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=u;a.download='DEMO_ONLY_events.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000)};
</script></html>'''.replace('DATA',data)
    (OUT/'눈가림_검토준비.html').write_text(page,encoding='utf-8')
    assert before==hashlib.sha256(inputs.read_bytes()).hexdigest()
    save('additional_preprocessing_validation.json',dict(status='passed_preprocessing_only',cases=len(rows),
        partition_records=len(split),blind_review_records=len(blind),exception_check_records=len(flags),
        source_recording_and_scoped_speaker_overlap_zero=True,input_unchanged=True,outcomes_remain_null=True,
        model_inference_run=False,new_realization_rates_run=False,
        acoustic_flags_unmeasured=True,empirical_validation_pending=True))
    print(json.dumps(dict(status='passed_preprocessing_only',cases=len(rows),components=report['components'],
        partition_counts=report['counts'],overlap=report['primary_overlap_counts'],full_components=report['fully_lexically_connected_components'])))

if __name__=='__main__':main()
