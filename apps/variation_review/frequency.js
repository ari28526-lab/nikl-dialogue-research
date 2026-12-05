'use strict';
const $=id=>document.getElementById(id),fmt=n=>n.toLocaleString('ko-KR');
let offset=0,page=null,current=null,picked=0,request=0,timer;
async function query(url,options){
  const res=await fetch(url,{cache:'no-store',...options}),data=await res.json();
  if(!res.ok)throw Error(data.error||'조회 실패');return data;
}
function report(e){$('msg').textContent=e.message;}
function batch(){
  const c=$('corpus').value;
  let n=Math.max(1,Math.min(current[c],Number($('start').value)||1));
  return '/b/'+c+'/'+current.id+'/'+(Math.floor((n-1)/32)*32)+'/';
}
function resetPanel(){
  current=null;picked++;$('panel').hidden=true;$('word').textContent='검토할 기본형 선택';
  $('desc').textContent='표에서 기본형을 선택하세요.';
}
async function select(row){
  const c=$('corpus').value,m=++picked;
  current=row;$('word').textContent=row.lemma+' / '+row.pos;$('panel').hidden=true;
  $('desc').textContent='판단 현황을 불러오는 중입니다.';
  $('start').value=1;$('start').max=row[c];
  try{
    const result=await query('/api/tally?'+new URLSearchParams({page:batch()}));
    if(m!==picked)return;
    $('desc').textContent='서울 '+fmt(row.seoul)+'회 · 모두 '+fmt(row.modu)+'회';
    $('stats').textContent='선택한 말뭉치에서 Group 확인 '+fmt(result.total-result.pending)+'건 · 미확정 '+fmt(result.pending)+'건';
    $('groups').replaceChildren(...Object.entries(result.groups).map(([g,n])=>{
      const li=document.createElement('li');li.textContent='Group '+g+' · '+fmt(n)+'건';return li;}));
    $('open').href=batch();$('panel').hidden=false;
    document.querySelectorAll('tbody tr').forEach(tr=>tr.classList.toggle('active',Number(tr.dataset.id)===row.id));
  }catch(e){report(e);}
}
async function load(){
  const seq=++request,c=$('corpus').value;resetPanel();$('rows').replaceChildren();$('msg').textContent='';
  try{
    const r=await query('/api/terms?'+new URLSearchParams({q:$('q').value.trim(),pos:$('pos').value.trim().toUpperCase(),corpus:c,
      ambiguous:$('amb').checked?'1':'0',offset}));
    if(seq!==request)return;page=r;
    $('scope').textContent='바른 v3.4.0 · 우리말샘 '+r.meta.dictionary+' · 두 말뭉치 전체 '+fmt(r.meta.forms)+'개 형태·품사 조합';
    $('count').textContent=r.total?fmt(offset+1)+'–'+fmt(offset+r.rows.length)+' / '+fmt(r.total)+'개':'검색 결과가 없습니다.';
    for(const x of r.rows){
      const tr=document.createElement('tr');tr.dataset.id=x.id;
      const b=document.createElement('button');b.textContent=x.lemma+' / '+x.pos;b.onclick=()=>select(x);
      tr.insertCell().append(b);tr.insertCell().textContent=fmt(x[c]);
      tr.insertCell().textContent=(1e6*x[c]/r.meta.totals[c].morphemes).toLocaleString('ko-KR',{maximumFractionDigits:2});
      tr.insertCell().textContent=fmt(x.groups_n);$('rows').append(tr);
    }
    $('prev').disabled=!offset;$('next').disabled=offset+r.rows.length>=r.total;
  }catch(e){report(e);}
}
for(const id of ['q','pos','corpus','amb'])$(id).oninput=()=>{offset=0;request++;resetPanel();clearTimeout(timer);timer=setTimeout(load,140);};
$('prev').onclick=()=>{offset-=30;load();};$('next').onclick=()=>{offset+=30;load();};
$('start').oninput=()=>{if(current)$('open').href=batch();};
$('open').onclick=()=>{try{localStorage.setItem('frequency-last-page',$('open').getAttribute('href'));}catch{}};
$('savePacket').onclick=async()=>{
  if(!current)return;
  const route=batch(), corpus=$('corpus').value==='modu'?'모두':'서울';
  const first=Number(route.split('/').at(-2))+1;
  const label=current.lemma.replace(/[\\/:*?"<>|]/g,'_');
  const name=corpus+'_'+label+'_'+current.pos+'_'+first+'-'+Math.min(first+31,current[$('corpus').value]);
  const status=$('saveStatus');
  $('savePacket').disabled=true;
  try{
    let folder;
    if(window.showDirectoryPicker){
      try{folder=await window.showDirectoryPicker({id:'frequency-review-packets',mode:'readwrite'});}
      catch(err){if(err.name!=='SecurityError')throw err;}
    }
    status.textContent='검토 묶음을 준비하고 있습니다.';
    const response=await fetch(route+'portable',{cache:'no-store'});
    if(!response.ok)throw Error('검토 묶음을 가져오지 못했습니다.');
    const id=/review-([a-f0-9]+)\.html/.exec(response.headers.get('Content-Disposition')||'');
    if(!id)throw Error('묶음 번호를 확인하지 못했습니다.');
    const filename=name+'_'+id[1]+'.html', data=await response.blob();
    if(folder){
      const handle=await folder.getFileHandle(filename,{create:true});
      const stream=await handle.createWritable();
      await stream.write(data);await stream.close();
      status.textContent='저장 완료 · '+folder.name+' / '+filename;
    }else{
      const url=URL.createObjectURL(data), a=document.createElement('a');
      a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
      status.textContent='다운로드한 '+filename+'을 Dropbox → 동형이의어 검토 → 검토묶음에 놓으세요.';
    }
  }catch(err){status.textContent=err.name==='AbortError'?'폴더 선택을 취소했습니다.':err.message;}
  finally{$('savePacket').disabled=false;}
};
$('answers').onchange=async e=>{
  try{
    const file=e.target.files[0];if(!file)return;if(file.size>32*1024*1024)throw Error('답변 파일 크기를 확인하세요.');
    const r=await query('/api/import',{method:'POST',headers:{'Content-Type':'application/json'},body:await file.text()});
    $('importResult').textContent='반영 '+r.accepted+'건 · 기존 중복 '+r.duplicates+'건';if(current)await select(current);
  }catch(err){$('importResult').textContent=err.message;}finally{e.target.value='';}
};
window.addEventListener('pageshow',()=>{
  try{const last=localStorage.getItem('frequency-last-page');if(/^\/b\/(seoul|modu)\/\d+\/\d+\/$/.test(last)){
    $('resume').hidden=false;$('resume').href=last;}}catch{}
  if(current)select(current);else load();
});
