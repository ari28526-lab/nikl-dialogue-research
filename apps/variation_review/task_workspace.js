'use strict';
const $ = id => document.getElementById(id);
const pack = JSON.parse($('packet').textContent);
const boundaries = ['같은 AP 내부','같은 IP 안의 AP 경계','IP 경계','IP 경계 없음 · AP 미결정','판정 불가'];
const tasks = {
  morph: ['형태 대응 재검토','새 분석에서 대응이 보류된 문자 범위와 품사를 확인하세요.'],
  grammar: ['문법구조 주석','표시된 어미와 앞뒤 발화에서 절 유형, 연결 기능, 독립 사용 여부를 기록하세요.'],
  prosody: ['운율구 주석','접점의 예상 운율을 적고, 발화를 들으며 관찰한 경계와 근거를 기록하세요.'],
  realization: ['현상 실현 판단','가능 환경의 적격성과 실제 발음을 판단하세요. 같은 접점의 운율 기록을 펼쳐 볼 수 있습니다.']
};
const kinds = {tense:'저해음 뒤 경음화',nasal:'비음 앞 비음화',liquid:'저해음 뒤 ㄹ',insert:'ㄴ삽입 가능 환경'};
function fields(c) {
  if(c.task==='morph')return {mapping:['형태 대응',['대응 확인','수정 제안','판정 불가']], correction:['형태소 범위·기본형·품사 메모']};
  if(c.task==='grammar')return {clause:['절 유형',['연결절','종결절','인용절','관형절','기타','불확실']],
    independence:['문법·의미 독립성',['독립적 사용','후속절 의존','불확실']],func:['어미의 문맥 기능']};
  if(c.task==='prosody')return {expected:['통사·의미에 따른 예상 묶음 (복수 가능)'],
    observed:['접점에서 관찰한 운율',boundaries],position:['표적의 AP/IP 내 위치'],cues:['성조·F0·휴지·길이·청취 근거']};
  const result = {eligibility:['가능 환경 적격성',['해당','제외','보류']]};
  if(c.kind==='liquid')return {...result,c1:['선행 자음',['구강 저해음','비음','부분 비음화','판정 불가']],
    c2:['후행 자음',['유음','비음','중간형','판정 불가']]};
  return {...result,realized:['청취한 실현',{tense:['경음','비경음','중간형','판정 불가'],
    nasal:['비음','구강음 유지','부분 비음화','판정 불가'],insert:['삽입','비삽입','부분·불확실','판정 불가']}[c.kind]]};
}
class TaskEngine extends PortableEngine {
  validateDecision(d,oid,ids) {
    const c=this.packet.details[oid].card, spec=fields(c);
    if(ids.length!==1 || !['saved','held'].includes(d?.status) || typeof d.heard!=='boolean')throw Error('작업 판단 형식이 다릅니다.');
    const out={status:d.status,heard:d.heard};
    for(const [k,entry] of Object.entries({...spec,note:['근거']})){
      const value=d[k];
      if(typeof value!=='string'||value.length>4000||(entry[1]&&value&&!entry[1].includes(value)))throw Error('허용되지 않은 입력입니다.');
      out[k]=value.trim();
    }
    if(d.status==='held'&&!out.note)throw Error('보류 이유를 적어 주세요.');
    if(d.status==='saved'&&!Object.keys(spec).some(k=>out[k]))throw Error('판단 항목을 입력하세요.');
    if(c.task==='prosody'&&out.observed&&out.observed!=='판정 불가'&&(!out.heard||!out.cues))throw Error('경계 관찰에는 청취와 단서 기록이 필요합니다.');
    if(c.task==='realization'){
      const observed=Object.keys(spec).filter(k=>k!=='eligibility'&&out[k]);
      if(observed.length&&(!out.heard||out.eligibility!=='해당'))throw Error('실현 기록 전 적격성을 확인하고 음성을 들으세요.');
      if(d.status==='saved'&&(!out.eligibility || (out.eligibility==='해당'&&Object.keys(spec).some(k=>!out[k]))))throw Error('적격성과 해당 실현값을 입력하거나 보류하세요.');
    }
    return out;
  }
}
const engines=new Map();
const key=t=>'research-review:'+pack.packet_id+':'+t;
function engine(t){
  if(!engines.has(t)){
    const details=Object.fromEntries(Object.entries(pack.details).filter(([,v])=>v.card.task===t));
    const base_states=Object.fromEntries(Object.keys(details).map(id=>[id,pack.base_states[id]]));
    const e=new TaskEngine({...pack,details,base_states,packet_id:pack.packet_id+':'+t});
    try {const old=localStorage.getItem(key(t));if(old)e.merge(JSON.parse(old));}
    catch{message('브라우저 기록을 복원하지 못했습니다. 마지막 답변 파일을 불러오세요.');}
    engines.set(t,e);
  }
  return engines.get(t);
}
function message(s){$('message').textContent=s;$('message').hidden=!s;}
function options(id,pairs){
  $(id).replaceChildren(...pairs.map(([v,t])=>new Option(t,v)));
}
let task='',card=null,dirty=false,heard=false,importFor='',revision=0;
function canLeave(){return !dirty||confirm('아직 저장하지 않은 입력이 있습니다. 이동할까요?');}
function cache(t){
  try{localStorage.setItem(key(t),JSON.stringify(engine(t).export()));return true;}
  catch{return false;}
}
function sync(t){
  let raw;
  try{raw=localStorage.getItem(key(t));}catch{return;}
  if(raw)engine(t).merge(JSON.parse(raw));
}
function reference(){
  if(task!=='realization')return;
  const e=engine('prosody'),entry=Object.values(e.packet.details).find(x=>x.card.link===card.link);
  const d=entry&&e.state(entry.card.id).decision;
  $('reference').textContent=d?[
    '운율구 기록 '+(d.status==='held'?'보류':'저장'), '예상 '+(d.expected||'미기록'),
    '관찰 '+(d.observed||'미기록'), '위치 '+(d.position||'미기록'), '근거 '+(d.cues||d.note||'미기록')
  ].join(' · '):'이 PC에 이 출현의 운율구 기록이 없습니다. 파일을 연결하거나 실현 판단을 먼저 기록할 수 있습니다.';
}
function render(id){
  const e=engine(task);card=e.packet.details[id].card;
  const state=e.state(id),d=state.decision||{};revision=state.revision;
  $('items').value=id;
  $('origin').textContent=(card.corpus==='seoul'?'서울':'모두')+' · '+card.uid;
  const chars=Array.from(card.text), mark=document.createElement('mark');
  mark.textContent=chars.slice(card.begin,card.end).join('');
  $('sentence').replaceChildren(chars.slice(0,card.begin).join(''),mark,chars.slice(card.end).join(''));
  $('target').textContent=[card.label,card.cue].filter(Boolean).join(' · ');
  const formatted=rows=>rows.map(r=>r.slice(-2).join('/')).join(' + ');
  $('morphs').textContent=(card.previous?'이전 '+formatted(card.previous)+' → 현재 ':'현재 ')+formatted(card.morphs);
  $('context').textContent=card.context.map(r=>r.text).join(' / ');
  $('sound').hidden=!card.audio;
  $('audio').pause();$('audio').removeAttribute('src');
  if(card.audio){
    $('audio').src=card.audio.path;
    $('times').textContent='원녹음 '+card.audio.start.toFixed(2)+'–'+card.audio.end.toFixed(2)+'초 · 발화 전체';
  }
  $('audio').load();
  heard=!!d.heard;
  const node=$('fields');node.replaceChildren();
  for(const [k,[title,choices]] of Object.entries(fields(card))){
    const label=document.createElement('label');label.textContent=title;
    const input=document.createElement(choices?'select':'textarea');input.id='field-'+k;
    if(choices)input.append(new Option('미기록',''),...choices.map(v=>new Option(v,v)));
    else{input.rows=2;input.maxLength=4000;}
    input.value=d[k]||'';label.append(input);node.append(label);
  }
  $('note').value=d.note||'';$('ref').hidden=task!=='realization';$('ref').open=false;reference();
  const reviews=Object.values(e.raw).filter(r=>r.decision);
  $('progress').textContent='이 작업 '+Object.keys(e.raw).length+'건 중 저장 '+reviews.filter(r=>r.decision.status==='saved').length+'건 · 보류 '+reviews.filter(r=>r.decision.status==='held').length+'건';
  e.preferences.last_card=id;dirty=false;
}
function list(prefer){
  const e=engine(task);
  const rows=Object.values(e.packet.details).map(v=>v.card).filter(c=>
    (!$('corpus').value||c.corpus===$('corpus').value)&&(!$('kind').value||c.kind===$('kind').value));
  options('items',rows.map((c,i)=>[c.id,(i+1)+'. '+(c.corpus==='seoul'?'서울':'모두')+' · '+c.label+(e.raw[c.id].decision?' · 기록 있음':'')]));
  if(rows.length)render(rows.some(c=>c.id===prefer)?prefer:rows[0].id);
}
function route(){
  task=location.hash.slice(1);
  const active=Object.hasOwn(tasks,task);
  $('home').hidden=active;$('desk').hidden=!active;$('audio').pause();message('');dirty=false;
  if(!active)return;
  $('title').textContent=tasks[task][0];$('guide').textContent=tasks[task][1];
  const e=engine(task), hasKinds=['prosody','realization'].includes(task);
  const corpora=[...new Set(Object.values(e.packet.details).map(v=>v.card.corpus))];
  options('corpus',[['','전체'],...corpora.map(c=>[c,c==='seoul'?'서울':'모두'])]);
  $('kindBox').hidden=!hasKinds;
  options('kind',[['','전체'],...(hasKinds?Object.entries(kinds):[])]);
  list(e.preferences.last_card);
}
function save(status){
  try{
    const e=engine(task),id=card.id;
    const d={status,heard,note:$('note').value};
    for(const k of Object.keys(fields(card)))d[k]=$('field-'+k).value;
    sync(task);
    e.review({kind:'review',request_id:crypto.randomUUID(),dataset_hash:e.packet.dataset_hash,
      legacy_hash:e.packet.legacy_hash,ids:[id],revisions:{[id]:revision},
      content_hashes:{[id]:card.content_hash},decision:d});
    e.preferences.last_card=id;const cached=cache(task);list(id);
    message(cached?'기록했습니다. 다른 PC로 옮기기 전에 답변 파일을 저장하세요.':'기록했습니다. 임시 저장이 불가능하므로 지금 답변 파일을 내려받으세요.');
  }catch(err){message(err.message);}
}
$('release').textContent=pack.release+' · 우리말샘 '+pack.dictionary;
for(const [t,[name,guide]] of Object.entries(tasks)){
  const a=document.createElement('a');a.href='#'+t;a.className='tile';a.id='open-'+t;
  const label=document.createElement('strong');label.textContent=name+' →';
  const sub=document.createElement('span');sub.textContent=guide;a.append(label,sub);$('tiles').append(a);
}
$('homeLink').onclick=ev=>{if(!canLeave())ev.preventDefault();};
$('audio').onplaying=()=>{heard=true;};
$('fields').oninput=$('note').oninput=()=>{dirty=true;};
$('items').onchange=()=>{if(canLeave())render($('items').value);else $('items').value=card.id;};
for(const id of ['corpus','kind'])$(id).onfocus=()=>{$(id).dataset.previous=$(id).value;};
for(const id of ['corpus','kind'])$(id).onchange=()=>{if(canLeave())list();else $(id).value=$(id).dataset.previous||'';};
$('next').onclick=()=>{const s=$('items');if(s.selectedIndex+1<s.length&&canLeave())render(s.options[s.selectedIndex+1].value);else if(s.selectedIndex+1===s.length)message('이 목록의 마지막 사례입니다.');};
$('save').onclick=()=>save('saved');$('hold').onclick=()=>save('held');
$('export').onclick=()=>{
  if(dirty){message('현재 입력을 먼저 저장하거나 보류하세요.');return;}
  const a=document.createElement('a'),url=URL.createObjectURL(new Blob([JSON.stringify(engine(task).export())],{type:'application/json'}));
  a.href=url;a.download=task+'_'+pack.packet_id.slice(0,8)+'_'+crypto.randomUUID().slice(0,8)+'.json';
  a.click();setTimeout(()=>URL.revokeObjectURL(url),5000);message('답변 JSON을 내려받았습니다. 다운로드 폴더에서 확인하세요.');
};
function importFile(t){if(!dirty||t!==task||canLeave()){importFor=t;$('file').click();}}
$('import').onclick=()=>importFile(task);$('readProsody').onclick=()=>importFile('prosody');
$('file').onchange=async ev=>{
  try{
    const f=ev.target.files[0];if(!f)return;
    if(f.size>32*1024*1024)throw Error('답변 파일이 너무 큽니다.');
    const t=importFor, bundle=JSON.parse(await f.text());sync(t);
    const result=engine(t).merge(bundle);const cached=cache(t);
    if(t===task)list(engine(t).preferences.last_card);else reference();
    message('답변 '+result.added+'건을 연결했습니다.'+(cached?'':' 임시 저장이 불가능합니다. 답변 파일을 보존하세요.'));
  }catch(err){message(err.message);}finally{ev.target.value='';}
};
window.addEventListener('beforeunload',ev=>{if(dirty){ev.preventDefault();ev.returnValue='';}});
window.addEventListener('hashchange',route);route();
