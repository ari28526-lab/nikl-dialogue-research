const $=id=>document.getElementById(id),F=Foundation,storageKey='variation-foundation-review-v3',previousStorageKey='variation-foundation-review-v2';
let events=[],selected=null,cutoff=Infinity,persistenceBlocked=false,blockedRaw=null,dirty=false,session=null,exposure=[],busy=false,unpersisted=false;
const busyControls=new Map();
function setBusy(value){busy=value;if(value){for(const node of document.querySelectorAll('button,input,select,textarea')){if(!busyControls.has(node))busyControls.set(node,node.disabled);node.disabled=true;}}else{for(const [node,disabled] of busyControls)node.disabled=disabled;busyControls.clear();}}
function active(){return session?F.streamEvents(events,session.layer==='legacy'?'':session.reviewer,session.layer):[];}
function guard(){if(busy){notice('저장 처리 중입니다. 완료 후 이동하세요.');return false;}return !dirty||confirm('저장하지 않은 입력이 있습니다. 버리고 이동할까요?');}
function audit(action,id=selected){if(session)exposure.push({event_id:crypto.randomUUID(),at:new Date().toISOString(),action,id,session_id:session.id,reviewer:session.reviewer,layer:session.layer,audio_not_blinded:true});}
window.addEventListener('beforeunload',e=>{if(dirty||unpersisted||busy){e.preventDefault();e.returnValue='';}});
function notice(s){$('notice').textContent=s;}
function el(tag,content,parent){const n=document.createElement(tag);n.textContent=content;if(parent)parent.append(n);return n;}
function download(name,data){const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));const a=el('a','');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function blockStore(raw,message){persistenceBlocked=true;blockedRaw=raw;$('blockedStatus').textContent='저장소 차단: '+message+' · 원문 보존 중. 판정 파일을 저장하세요.';$('recover').hidden=false;}
function decodeStore(raw){const data=JSON.parse(raw||'null');if(!data)return {events:[],exposure:[]};return {events:F.merge(bundle,[],data),exposure:F.mergeExposure([],data.exposure===undefined?[]:data.exposure)};}
function openStore(){return new Promise((resolve,reject)=>{
 if(!window.indexedDB){reject(Error('트랜잭션 저장소 미지원'));return;}
 const request=indexedDB.open(storageKey,1);
 request.onupgradeneeded=()=>request.result.createObjectStore('snapshots');
 request.onerror=()=>reject(request.error);
 request.onsuccess=()=>resolve(request.result);
});}
const database=openStore();
async function readStoredRaw(){const db=await database;return new Promise((resolve,reject)=>{
 const tx=db.transaction('snapshots','readonly'),req=tx.objectStore('snapshots').get('current');
 req.onsuccess=()=>resolve(req.result??null);req.onerror=()=>reject(req.error);
});}
async function save(candidate){
 if(persistenceBlocked)return {...candidate,persisted:false,error:'기존 저장소 검증 실패로 쓰기 차단'};
 try{const db=await database;return await new Promise((resolve,reject)=>{
   const tx=db.transaction('snapshots','readwrite'),store=tx.objectStore('snapshots'),req=store.get('current');let merged,failure;
   req.onsuccess=()=>{try{
     let stored;try{stored=decodeStore(req.result??null);}catch(e){blockStore(req.result??null,e.message);throw e;}
     merged={events:F.merge(bundle,stored.events,{schema:F.schema,events:candidate.events}),exposure:F.mergeExposure(F.mergeExposure(stored.exposure,candidate.exposure),exposure)};
     store.put(JSON.stringify({schema:F.schema,...merged}),'current');
   }catch(e){failure=e;tx.abort();}};
   tx.oncomplete=()=>{const combined=F.mergeExposure(merged.exposure,exposure);resolve({...merged,exposure:combined,persisted:true,pendingExposure:combined.length!==merged.exposure.length});};
   tx.onabort=()=>reject(failure||tx.error||Error('저장 트랜잭션 중단'));
   tx.onerror=()=>{}; // onabort reports failure; no partially committed state.
 });}catch(e){return {...candidate,persisted:false,error:e.message};}
}
setBusy(true);
const storageReady=(async()=>{try{
 const raw=await readStoredRaw();blockedRaw=raw===null?(localStorage.getItem(storageKey)??localStorage.getItem(previousStorageKey)):raw;
 const loaded=decodeStore(blockedRaw);events=loaded.events;exposure=loaded.exposure;
 }catch(e){blockStore(blockedRaw,e.message);}finally{setBusy(false);}})();
$('recover').onclick=()=>{const a=el('a','');a.href=URL.createObjectURL(new Blob([blockedRaw??''],{type:'text/plain'}));a.download='blocked_storage_original.txt';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);};
const definitions={pack:['검토 묶음',[['pilot','파일럿 8건'],['next','조정 64건'],['all','준비 808건']]],kind:['현상',[['','전체'],...Array.from(new Map(bundle.records.map(r=>[r.kind,r.label])))]],corpus:['말뭉치',[['','전체'],['seoul','서울'],['modu','모두']]],scope:['어절',[['','전체'],['intra_eojeol','어절 안'],['inter_eojeol','어절 사이']]],partition:['용도',[['','전체'],['calibration','조정'],['evaluation','평가']]],screen:['자동 적격성 선별',[['','전체'],['hold','검토 보류'],['pending_human_eligibility','사람 적격성 대기']]],state:['판정 상태'],boundary:['운율 경계'],eligibility:['적격성'],morph_structure:['형태 구조'],coda:['종성'],onset:['초성'],vowel:['모음'],frequency_side:['빈도 기준',[['left','앞 형태소'],['right','뒤 형태소']]],frequency_missing:['빈도 결측',[['','전체'],['known','알려짐'],['missing','결측']]]};
for(const [id,[label,options]] of Object.entries(definitions)){
 const l=el('label',label,$('filters')),s=el('select','',l);s.id=id;
 const factor={coda:'left_coda',onset:'right_onset',vowel:'right_vowel'}[id];
 const opts=options||(factor?[['','전체'],...[...new Set(bundle.records.map(r=>r.factors[factor]))].map(v=>[v,v])]:[['','전체'],...F.enums[id].map(v=>[v,v])]);
 for(const [v,t] of opts)s.add(new Option(t,v));s.oninput=draw;
}
for(const [id,label] of [['query','전사·형태소·품사·ID·어휘키'],['subtype','하위 유형'],['frequency_min','형태소+품사 빈도 최솟값']]){const l=el('label',label,$('filters')),i=el('input','',l);i.id=id;if(id==='frequency_min'){i.type='number';i.min=0;}i.oninput=draw;}
let pair='',lexical='';
function filters(){return Object.fromEntries([...Object.keys(definitions),'query','subtype','frequency_min'].map(k=>[k,$(k).value]).concat([['combination_key',pair],['lexical_key',lexical]]));}
function visible(){return F.filter(bundle,active(),filters());}
function draw(){if(!session){$('list').replaceChildren();return;}const rows=visible(),s=F.summary(rows,active());$('summary').textContent=`현재 후보 ${s.candidates}건 · 소스 ${s.sources} · 소스 내 화자 ${s.speakers_source_scoped} · 형태소쌍 ${s.morph_pairs}종 · 연구자 입력 어휘키 ${s.confirmed_lexemes}종 | 결측: 화자 ${s.missing_speaker}, 형태소쌍 ${s.missing_pair}, 앞/뒤 빈도 ${s.missing_left_frequency}/${s.missing_right_frequency}, 접점 시각 ${s.missing_contact}. 미검토 ${s.unreviewed}건. 실현율: 미산출.`;
 $('list').replaceChildren();for(const r of rows){const b=el('button',`${r.corpus} · ${session.layer==='boundary'?'발화':r.label}\n${r.text} [${F.latest(active(),r.id).state}]`,$('list'));b.onclick=()=>show(r.id);}}
function show(id){if(!session||!guard())return;dirty=false;selected=id;audit('open',id);const r=bundle.records.find(r=>r.id===id),a=F.latest(active(),id),d=$('detail');d.replaceChildren();
 const blind=session.layer==='boundary';
 const syllableBox=el('div','',d);syllableBox.innerHTML=SyllableLabels.html(r.text,blind?null:r.a,blind?null:r.b,blind?null:r.id);
 el('h2',(blind?'발화 경계 검토':r.label)+' · '+r.corpus,d);const p=el('p','',d),chars=Array.from(r.text);if(blind)p.textContent=r.text;else{p.append(chars.slice(0,r.a).join(''));el('mark',chars.slice(r.a,r.b+1).join(''),p);p.append(chars.slice(r.b+1).join(''));}
 if(!blind){
 el('p',`${r.morphLeft||'연결 미정'} → ${r.morphRight||'연결 미정'} · ${r.scope}`,d);
 el('small',`${r.source} · ${r.uid} · ${r.partition}`,d);
 const context=el('details','',d);el('summary','앞뒤 발화 문맥',context);el('pre',JSON.stringify(r.context||[],null,2),context);
 const original=el('a','원음 파일 열기',d);original.href=r.source_audio_uri;original.target='_blank';
 el('p',`자동 환경: ${r.subtype}; 세부 기제·합성 여부는 연구자 검토 대기. 형태소+품사 빈도(해당 말뭉치): 앞 ${r.left_frequency??'미정'}, 뒤 ${r.right_frequency??'미정'}.`,d);
 const compare=el('button','동일 형태소+품사 조합의 출현 비교',d);compare.disabled=!r.combination_key;compare.onclick=()=>{pair=r.combination_key;$('pack').value='all';draw();notice('현재 필터 안에서 같은 형태소쌍을 표시합니다. 같은 어휘·합성어임을 뜻하지 않습니다.');};
 const lexCompare=el('button','연구자 확인 어휘·형태 조합 비교',d);lexCompare.disabled=!a.lexical_key;lexCompare.onclick=()=>{lexical=a.lexical_key;pair='';$('pack').value='all';draw();};
 el('p','자동 선별(음성 판정 아님): '+JSON.stringify(r.candidate_screen||{}),d);
 }
 if(blind){const context=el('details','',d);el('summary','앞뒤 발화 문맥',context);el('pre',JSON.stringify(r.context||[],null,2),context);}
 const audio=el('audio','',d);audio.controls=true;audio.preload='none';audio.src=r.audio;audio.style.display='block';audio.ontimeupdate=()=>{if(audio.currentTime>=cutoff){audio.pause();cutoff=Infinity;}};
 audio.onplay=()=>audit('audio_play',id);
 for(const whole of (blind?[true]:[true,false])){const b=el('button',whole?'발화 전체 듣기':'표적 청취 범위 듣기',d);b.onclick=async()=>{cutoff=whole?Infinity:r.window[1];audio.currentTime=whole?0:r.window[0];try{await audio.play();}catch(e){notice('음성 경로를 확인하세요: '+e.message);}};}
 el('p',`청취 범위 ${r.window.join('–')}초; 접점 시각 ${r.contact_known?'기존 정렬 연결 있음·사람 확인 필요':'미정'}. 경계 검토에는 전체 운율 맥락을 확보하세요.`,d);
 if(!blind){const source=el('details','',d);el('summary','ID·수정판·음성·주석 연결 근거',source);el('pre',JSON.stringify({id:r.id,revision:r.revision,sha:r.sha,source_audio:r.source_audio,factors:r.factors,holds:r.holds},null,2),source);
 const refs=el('p','',d);for(const [name,url] of [['기존 파일럿 대조','../prosody_real_pilot_20261110/청취_대조표.html'],['운율 부가 기준','../prosody_review_criteria_20261110/운율검토_보완기준.html']]){const link=el('a',name+' ',refs);link.href=url;link.target='_blank';}
 }
 el('h3','연구자 판정 — 관찰과 해석을 따로 기록',d);
 const labels={state:'검토 상태',boundary:'운율 경계',segment:'관찰된 자음열/연속 음향 특성',note:'원음·문맥·근거 메모',eligibility:'적격성',subtype:'연구자 하위 유형',morph_structure:'형태 구조',lexical_key:'연구자 확인 어휘·형태 조합 키',interpretation:'도출 과정 해석(복수 가능)',missing_reason:'판정 불가·결측 이유',used_cues:'경계 판정 단서·위치',shared_cues:'분절 판단과 공유한 단서',independence:'순환·독립성 점검',reviewer:'검토자',ap_position:'AP 내 위치·거리·근거',ip_position:'IP 내 위치·거리·근거'};
 const controls={};for(const k of F.fields){const l=el('label',labels[k],d);l.hidden=(blind&&!['state','boundary','used_cues','shared_cues','independence','reviewer','ap_position','ip_position'].includes(k))||(session.layer==='segment'&&['boundary','used_cues','shared_cues','independence','ap_position','ip_position'].includes(k));const input=el(F.enums[k]?'select':'textarea','',l);input.id='review_'+k;if(F.enums[k])for(const v of F.enums[k])input.add(new Option(v,v));input.value=k==='reviewer'?(session.layer==='legacy'?(a.reviewer||'미상'):session.reviewer):a[k];if(k==='reviewer'||session.layer==='legacy')input.disabled=true;input.oninput=()=>{dirty=true;};controls[k]=input;}
 const commit=el('button','판정 저장 · 새 이력 추가',d);commit.disabled=session.layer==='legacy';commit.onclick=async()=>{if(busy)return;setBusy(true);commit.disabled=true;try{const value=Object.fromEntries(F.fields.map(k=>[k,controls[k].value]));const next=F.append(bundle,events,id,value,crypto.randomUUID(),new Date().toISOString(),{stored_segment_visible:!$('boundaryOnly').checked,audio_not_blinded:true,rules_version:'prosody_review_response_v1',session_id:session.id,exposure_event_ids:exposure.filter(e=>e.session_id===session.id&&e.id===id).map(e=>e.event_id),exposure_scope:'this_app_session_only_not_proof_of_independence'}, {reviewer:session.reviewer,layer:session.layer});const result=await save({events:next,exposure:[...exposure]});events=result.events;exposure=F.mergeExposure(result.exposure,exposure);unpersisted=!result.persisted||!!result.pendingExposure;dirty=false;setBusy(false);draw();show(id);notice(result.persisted?'새 판정을 저장했습니다. 다른 창의 이력도 보존됩니다.':'메모리에만 보존했습니다: '+result.error+' · 판정 파일로 저장하세요.');}catch(e){notice(e.message);}finally{setBusy(false);commit.disabled=session.layer==='legacy';}};
 const history=el('details','',d);history.hidden=$('boundaryOnly').checked;el('summary','이 사례 변경 이력',history);el('pre',JSON.stringify(active().filter(e=>e.id===id),null,2),history);
}
$('clear').onclick=()=>{pair='';lexical='';for(const k of Object.keys(definitions))$(k).selectedIndex=0;for(const k of ['query','subtype','frequency_min'])$(k).value='';draw();};
$('export').onclick=()=>download('음운변이_판정이력.json',{schema:F.schema,events,exposure});
async function importData(data){
 if(busy)throw Error('저장 처리 중');
 // Validate the entire payload before guard, dirty changes, or any state mutation.
 const next=[F.schema,F.legacySchema].includes(data?.schema)?F.merge(bundle,events,data):F.legacy(bundle,events,data);
 const nextExposure=F.mergeExposure(exposure,data.exposure===undefined?[]:data.exposure);
 if(!guard())return;
 setBusy(true);
 try{const result=await save({events:next,exposure:nextExposure});events=result.events;exposure=F.mergeExposure(result.exposure,exposure);dirty=false;unpersisted=!result.persisted||!!result.pendingExposure;setBusy(false);draw();if(selected)show(selected);notice(result.persisted?'판정 이력 가져오기 완료. 기존 파일은 보존됩니다.':'메모리로만 가져왔습니다: '+result.error+' · 판정 파일로 저장하세요.');}finally{setBusy(false);}
}
$('import').onchange=async e=>{try{await importData(JSON.parse(await e.target.files[0].text()));}catch(err){notice('가져오기 전체 보류: '+err.message);}};
$('foundationLegacy').onclick=async()=>{try{const data=JSON.parse(localStorage.getItem('variation-foundation-review-v1')||'null');if(!data)throw Error('v1 기록 없음. 이전 화면에서 파일로 내보내 불러오세요.');await importData(data);}catch(e){notice(e.message);}};
$('legacy').onclick=async()=>{try{const data=JSON.parse(localStorage.getItem(bundle.version)||'null');if(!data)throw Error('같은 브라우저에 기록 없음. 기존 화면에서 JSON을 내보내 불러오세요.');await importData({version:bundle.version,...data});}catch(e){notice(e.message);}};
$('previousStore').onclick=async()=>{try{const data=JSON.parse(localStorage.getItem(previousStorageKey)||'null');if(!data)throw Error('이전 v2 기록 없음');await importData(data);}catch(e){notice('가져오기 전체 보류: '+e.message);}};
$('counts').onclick=()=>download('후보_결측_현황.json',{scope:'approved_preparation_sample_only',filters:filters(),summary:F.summary(visible(),active()),outcome_analysis:'not_run'});
$('startSession').onclick=()=>{if(!guard())return;const reviewer=$('sessionReviewer').value.trim();if(!reviewer){notice('검토자 ID를 입력하세요.');return;}dirty=false;session={id:crypto.randomUUID(),reviewer,layer:$('sessionLayer').value};$('boundaryOnly').checked=session.layer==='boundary';pair='';lexical='';for(const k of Object.keys(definitions))$(k).selectedIndex=0;for(const k of ['query','subtype','frequency_min'])$(k).value='';for(const k of [...Object.keys(definitions),'query','subtype','frequency_min'])$(k).parentElement.hidden=session.layer==='boundary'&&!['pack','corpus','partition','state'].includes(k);$('sessionStatus').textContent='현재 세션: '+reviewer+' / '+session.layer+' · 검토자·층별 이력을 별도 보존합니다.';audit('session_start',null);draw();show(bundle.pilot[0]);};
draw();
