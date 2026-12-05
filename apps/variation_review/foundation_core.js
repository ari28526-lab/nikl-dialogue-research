/* Pure metadata queries and append-only reviewer events. No outcome aggregation. */
const Foundation = (() => {
  const schema = 'variation_foundation_reviews.v2';
  const legacySchema = 'variation_foundation_reviews.v1';
  function streamKey(e){return JSON.stringify([e.id,e.stream?.reviewer||'',e.stream?.layer||'legacy']);}
  function stable(x){return JSON.stringify(x, function(k,v){return v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v;});}
  function streamEvents(events,reviewer,layer){return events.filter(e=>(e.stream?.reviewer||'')===reviewer&&(e.stream?.layer||'legacy')===layer);}
  const fields = ['state','boundary','segment','note','eligibility','subtype','morph_structure','lexical_key','interpretation','missing_reason','used_cues','shared_cues','independence','reviewer','ap_position','ip_position'];
  const enums = {
    state:['미검토','진행 중','검토 완료','다시 듣기'],
    boundary:['미정','동일 AP','IP 내부 AP 경계','IP 경계','IP 경계 없음·AP 미정'],
    eligibility:['미정','적격','부적격','판정 불가'],
    independence:['미점검','표적 실현 비참조·공유 단서 점검 완료','공유 단서 있음','독립성 불명'],
    morph_structure:['미정','형태소 내부','합성','파생','활용','기타 형태소 경계','어절 사이'],
  };
  function empty(){return {state:'미검토',boundary:'미정',segment:'',note:'',eligibility:'미정',subtype:'',morph_structure:'미정',lexical_key:'',interpretation:'',missing_reason:'',used_cues:'',shared_cues:'',independence:'미점검',reviewer:'',ap_position:'',ip_position:''};}
  function validateValue(v){
    if(!v || typeof v!=='object' || Array.isArray(v))throw Error('판정 객체 형식 오류');
    for(const k of fields) if(typeof v[k]!=='string') throw Error('판정 필드 오류: '+k);
    for(const [k,options] of Object.entries(enums)) if(!options.includes(v[k]))throw Error('판정 범주 오류: '+k);
  }
  function latest(events,id){return events.filter(e=>e.id===id).at(-1)?.value || empty();}
  function validateEvents(bundle,events){
    if(!Array.isArray(events)) throw Error('이력 형식 오류');
    const records=new Map(bundle.records.map(r=>[r.id,r])),seen=new Map(),eventIds=new Set();
    for(const e of events){const r=records.get(e.id);
      if(!r || r.revision!==e.revision || r.sha!==e.sha)throw Error('ID·수정판·음성 SHA 불일치');
      if(typeof e.event_id!=='string'||!e.event_id||eventIds.has(e.event_id))throw Error('이벤트 ID 중복/누락');
      if(e.at===null ? e.timestamp_status!=='unknown_legacy' : typeof e.at!=='string'||!Number.isFinite(Date.parse(e.at)))throw Error('이벤트 시각 오류');
      if(e.stream && (typeof e.stream.reviewer!=='string'||!e.stream.reviewer.trim()||!['boundary','segment','adjudication'].includes(e.stream.layer)))throw Error('검토자·층 오류');
      if((seen.get(streamKey(e))||null)!==e.previous)throw Error('이력 분기 또는 순서 불일치');
      validateValue(e.value);seen.set(streamKey(e),e.event_id);eventIds.add(e.event_id);
    }
  }
  function append(bundle,events,id,value,eventId,at,presentation=null,stream=null){
    validateValue(value);const r=bundle.records.find(r=>r.id===id);if(!r)throw Error('알 수 없는 ID');
    const e={event_id:eventId,id,revision:r.revision,sha:r.sha,at,previous:null,value:{...value}};
    if(stream)e.stream={...stream};
    e.previous=events.filter(x=>streamKey(x)===streamKey(e)).at(-1)?.event_id||null;
    if(at===null)e.timestamp_status='unknown_legacy';
    if(presentation)e.presentation={...presentation};
    const next=[...events,e];validateEvents(bundle,next);return next;
  }
  function merge(bundle,current,incoming){
    if(!incoming||![schema,legacySchema].includes(incoming.schema))throw Error('검토 파일 형식 불일치');
    validateEvents(bundle,current);validateEvents(bundle,incoming.events);
    const known=new Map(current.map(e=>[e.event_id,e])),next=[...current];
    for(const e of incoming.events){
      if(known.has(e.event_id)){if(stable(known.get(e.event_id))!==stable(e))throw Error('같은 이벤트 ID 내용 충돌');}
      else {next.push(e);known.set(e.event_id,e);}
    }
    validateEvents(bundle,next);return next;
  }
  function legacy(bundle,current,data){
    if(!data||data.version!==bundle.version||!data.answers||typeof data.answers!=='object'||Array.isArray(data.answers))throw Error('구형 판정 파일 형식 오류');
    let next=[...current];
    for(const [id,a] of Object.entries(data.answers)){
      const r=bundle.records.find(r=>r.id===id);
      if(!r||r.revision!==a.revision||r.sha!==a.sha)throw Error('구형 판정 연결 불일치');
      for(const k of ['state','boundary','segment','note'])if(typeof a[k]!=='string')throw Error('구형 판정 값 오류');
      const value={...empty(),state:a.state,boundary:a.boundary,segment:a.segment,note:a.note};
      const existing=streamEvents(next,'','legacy').filter(e=>e.id===id);
      if(existing.length){if(!['state','boundary','segment','note'].every(k=>latest(existing,id)[k]===value[k]))throw Error('기존 판정과 충돌: 보존 후 별도 검토 필요');continue;}
      next=append(bundle,next,id,value,'legacy:'+id,a.updated||null);
    }
    return next;
  }
  function mergeExposure(current,incoming=[]){
    const validate=rows=>{
      if(!Array.isArray(rows))throw Error('노출 이력 배열 형식 오류');
      const seen=new Set();
      for(const e of rows){
        if(!e||typeof e!=='object'||Array.isArray(e)||typeof e.event_id!=='string'||!e.event_id||seen.has(e.event_id))throw Error('노출 이벤트 ID 중복/누락');
        for(const k of ['session_id','reviewer','layer','action','at'])if(typeof e[k]!=='string'||!e[k])throw Error('노출 필드 오류: '+k);
        if(!Number.isFinite(Date.parse(e.at))||!['session_start','open','audio_play'].includes(e.action)||!['boundary','segment','adjudication','legacy'].includes(e.layer)||!(e.id===null||typeof e.id==='string')||e.audio_not_blinded!==true)throw Error('노출 값 오류');
        seen.add(e.event_id);
      }
    };
    validate(current);validate(incoming);
    const next=[...current],known=new Map(current.map(e=>[e.event_id,e]));
    for(const e of incoming){if(known.has(e.event_id)){if(stable(known.get(e.event_id))!==stable(e))throw Error('같은 노출 ID 내용 충돌');}else{next.push(e);known.set(e.event_id,e);}}
    return next;
  }
  function filter(bundle,events,f={}){
    const ids=f.pack==='pilot'?new Set(bundle.pilot):f.pack==='next'?new Set(Object.values(bundle.groups).flat()):null;
    if(f.frequency_min!==undefined&&f.frequency_min!==''&&(!Number.isFinite(Number(f.frequency_min))||Number(f.frequency_min)<0))throw Error('빈도 최솟값은 0 이상 숫자여야 합니다');
    return bundle.records.filter(r=>{
      const a=latest(events,r.id),q=(f.query||'').trim().toLocaleLowerCase();
      if(ids&&!ids.has(r.id))return false;
      for(const k of ['kind','corpus','scope','partition','combination_key'])if(f[k]&&r[k]!==f[k])return false;
      for(const k of ['state','boundary','eligibility','morph_structure','lexical_key'])if(f[k]&&a[k]!==f[k])return false;
      if(f.subtype && !(a.subtype||r.subtype).includes(f.subtype))return false;
      if(f.screen && r.candidate_screen?.primary_status!==f.screen)return false;
      for(const [field,factor] of [['coda','left_coda'],['onset','right_onset'],['vowel','right_vowel']])if(f[field]&&r.factors[factor]!==f[field])return false;
      const frequency=r[(f.frequency_side||'left')+'_frequency']??null;
      if(f.frequency_missing==='missing'&&frequency!==null)return false;
      if(f.frequency_missing==='known'&&frequency===null)return false;
      if(f.frequency_min!==undefined&&f.frequency_min!==''&&(frequency===null||frequency<Number(f.frequency_min)))return false;
      return !q||[r.text,r.morphLeft,r.morphRight,r.uid,r.id,r.combination_key,a.lexical_key,a.note].join(' ').toLocaleLowerCase().includes(q);
    });
  }
  function summary(rows,events){
    const count=fn=>new Set(rows.map(fn).filter(x=>x!==null&&x!=='')).size;
    return {candidates:rows.length,sources:count(r=>JSON.stringify([r.corpus,r.source])),speakers_source_scoped:count(r=>r.speaker_key),
      morph_pairs:count(r=>r.combination_key),confirmed_lexemes:count(r=>latest(events,r.id).lexical_key||null),
      missing_speaker:rows.filter(r=>r.speaker_key===null).length,missing_pair:rows.filter(r=>r.combination_key===null).length,
      missing_left_frequency:rows.filter(r=>r.left_frequency==null).length,missing_right_frequency:rows.filter(r=>r.right_frequency==null).length,
      missing_contact:rows.filter(r=>!r.contact_known).length,unreviewed:rows.filter(r=>latest(events,r.id).state==='미검토').length,
      realization_rate:null,analysis_status:'not_run'};
  }
  return {schema,legacySchema,streamEvents,fields,enums,empty,latest,append,merge,legacy,mergeExposure,validateEvents,filter,summary};
})();
if(typeof module!=='undefined')module.exports=Foundation;
