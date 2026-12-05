// R1-R4 regression: synthetic judgments, isolated Edge contexts, no audio playback.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const F=require('../apps/variation_review/foundation_core.js');
const dir=path.resolve('outputs/reviews/variation_foundation_preservation_fix_20261111');
const out=path.resolve(process.argv[2]||path.join(dir,'regression'));
if(fs.existsSync(path.join(out,'result.json')))throw Error('Use fresh result directory');
fs.mkdirSync(out,{recursive:true});
const b=JSON.parse(fs.readFileSync(path.join(dir,'exploration_bundle.json'),'utf8')),r=b.records[0];
const v={...F.empty(),state:'진행 중',note:'same',reviewer:'A'};
const current=F.append(b,[],r.id,v,'A-event','2026-11-11T00:00:00Z',null,{reviewer:'A',layer:'segment'});
const old={version:b.version,answers:{[r.id]:{state:v.state,boundary:v.boundary,segment:v.segment,note:v.note,revision:r.revision,sha:r.sha}}};
const checks=[];
function pass(name){checks.push(name);}
for(const note of ['same','different old evidence']){
 old.answers[r.id].note=note;
 const after=F.legacy(b,current,old),before=F.legacy(b,[],old);
 assert.equal(after.length,2);assert.equal(F.streamEvents(after,'','legacy').length,1);
 assert.equal(F.merge(b,before,{schema:F.schema,events:current}).length,2);
 assert.equal(F.legacy(b,after,old).length,2);
 assert.deepEqual(after[0],current[0]);
}
pass('R2 legacy answers coexist in either import order, equal or different values; repeat import idempotent');
assert.throws(()=>F.mergeExposure([],[null]));
assert.throws(()=>F.mergeExposure([],{}));
const exp={event_id:'x',session_id:'s',reviewer:'A',layer:'segment',action:'open',at:'2026-11-11T00:00:00Z',id:r.id,audio_not_blinded:true};
assert.throws(()=>F.mergeExposure([exp],[{...exp,reviewer:'B'}]));
assert.deepEqual(F.mergeExposure([exp],[exp]),[exp]);pass('R3 exposure validation and collision preservation');
const {chromium}=require(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'msedge'});
 const contexts=[];
 try{
  const url=pathToFileURL(path.join(dir,'탐색준비.html')).href,key='variation-foundation-review-v3';
  async function context(){const c=await browser.newContext();contexts.push(c);return c;}
  async function open(c,name,layer='segment') {const p=await c.newPage();await p.goto(url);await p.evaluate(()=>storageReady);await p.fill('#sessionReviewer',name);await p.selectOption('#sessionLayer',layer);await p.click('#startSession');return p;}
  async function commit(p,note){await p.fill('#review_note',note);await p.getByRole('button',{name:'판정 저장 · 새 이력 추가',exact:true}).click();await p.waitForFunction(()=>!busy);}
  async function saved(p){return p.evaluate(async()=>JSON.parse(await readStoredRaw()));}
  const c=await context(),a=await open(c,'A'),d=await open(c,'B');
  await commit(a,'A first');const first=await saved(a);await commit(d,'B second');
  const second=await saved(d);assert.equal(second.events.length,2);assert.deepEqual(second.events[0],first.events[0]);
  assert(second.exposure.some(e=>e.reviewer==='A'));assert(second.exposure.some(e=>e.reviewer==='B'));
  pass('R1 stale tabs preserve other reviewer events and exposures');
  const c2=await context(),p=await open(c2,'A'),q=await open(c2,'B');
  await Promise.all([commit(p,'simultaneous A'),commit(q,'simultaneous B')]);assert.equal((await saved(p)).events.length,2);
  pass('R1 simultaneous tabs serialize merge/write');
  const c3=await context(),x=await open(c3,'SAME'),y=await open(c3,'SAME');
  await Promise.all([commit(x,'branch X'),commit(y,'branch Y')]);
  const disk=await saved(x);assert.equal(disk.events.length,1);
  const states=await Promise.all([x,y].map(p=>p.evaluate(()=>({unpersisted,events}))));
  assert.equal(states.filter(s=>s.unpersisted).length,1);assert(states.some(s=>s.events[0].value.note!==disk.events[0].value.note));
  pass('R1 same-stream concurrent branch rejected on disk, pending judgment retained in memory');
  const c4=await context(),z=await open(c4,'DIRTY');await z.fill('#review_note','keep unsaved form');
  const snapshot=()=>z.evaluate(async()=>({events,exposure,dirty,unpersisted,raw:await readStoredRaw(),form:document.querySelector('#review_note').value}));
  const before=await snapshot();
  for(const exposures of [[null],{},[{...exp,at:'bad'}]]){
   const result=await z.evaluate(async data=>{try{await importData(data);return 'accepted';}catch(e){return e.message;}},{schema:F.schema,events:current,exposure:exposures});
   assert.notEqual(result,'accepted');assert.deepEqual(await snapshot(),before);
  }
  pass('R3 malformed exposure leaves events/exposure/dirty/form/storage exactly unchanged');
  // Validate UI catch message as well, without triggering a discard prompt on invalid data.
  await z.locator('#import').setInputFiles({name:'bad.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({schema:F.schema,events:current,exposure:[null]}))});
  await z.waitForFunction(()=>document.querySelector('#notice').textContent.includes('전체 보류'));
  assert.deepEqual(await snapshot(),before);pass('R3 rejected UI import is atomic');
  const c5=await context(),l=await open(c5,'VIEWER','legacy');
  const legacyEvents=F.append(b,[],r.id,{...v,reviewer:'ORIGINAL_REVIEWER'},'old-event','2026-11-11T00:00:00Z');
  await l.evaluate(async data=>await importData(data),{schema:F.legacySchema,events:legacyEvents});
  await l.evaluate(id=>show(id),r.id);
  assert.equal(await l.locator('#review_reviewer').inputValue(),'ORIGINAL_REVIEWER');
  assert.match(await l.locator('#sessionStatus').innerText(),/VIEWER/);assert.deepEqual((await saved(l)).events,legacyEvents);
  assert(await l.locator('#review_note').isDisabled());pass('R4 legacy original reviewer displayed and events unchanged; viewer separate');
  const c6=await context(),m=await c6.newPage();await m.goto(url);
  const previous=JSON.stringify({schema:F.schema,events:current,exposure:[]});
  await m.evaluate(data=>localStorage.setItem('variation-foundation-review-v2',data),previous);await m.reload();await m.evaluate(()=>storageReady);
  assert.deepEqual(await m.evaluate(()=>events),current);
  await m.fill('#sessionReviewer','MIGRATION');await m.selectOption('#sessionLayer','segment');await m.click('#startSession');await commit(m,'new');
  assert.equal((await saved(m)).events.length,2);assert.equal(await m.evaluate(()=>localStorage.getItem('variation-foundation-review-v2')),previous);
  pass('R1 new store copies v2 read-only; existing event payload and old store unchanged');
  const c7=await context(),n=await open(c7,'NO_LOCK');
  await n.evaluate(async()=>{(await database).close();});await commit(n,'pending');
  assert.equal(await n.evaluate(()=>events.length),1);assert.equal(await n.evaluate(()=>events.length),1);assert(await n.evaluate(()=>unpersisted));
  pass('R1 closed database fails closed and retains exportable pending event');
  const c8=await context(),t=await open(c8,'IN_FLIGHT');await t.fill('#review_note','saved snapshot');
  await t.evaluate(async()=>{window.hold=true;const db=await database;const tx=db.transaction('snapshots','readwrite'),s=tx.objectStore('snapshots');function spin(){const q=s.get('current');q.onsuccess=()=>{if(window.hold)spin();};}spin();});
  await t.getByRole('button',{name:'판정 저장 · 새 이력 추가',exact:true}).click();await t.waitForFunction(()=>busy);
  assert(await t.locator('#review_note').isDisabled());assert(await t.locator('#import').isDisabled());assert(await t.locator('#export').isDisabled());
  const auditId=await t.evaluate(()=>{audit('audio_play');return exposure.at(-1).event_id;});
  await t.evaluate(()=>{window.hold=false;});await t.waitForFunction(()=>!busy);
  assert.equal(await t.locator('#review_note').inputValue(),'saved snapshot');assert(!(await t.locator('#review_note').isDisabled()));
  assert(await t.evaluate(id=>exposure.some(e=>e.event_id===id),auditId));assert((await saved(t)).exposure.some(e=>e.event_id===auditId));
  pass('Async write delay freezes form/import/export and preserves in-flight synthetic exposure in memory and disk');
  await t.evaluate(async data=>{window.hold=true;const db=await database;const tx=db.transaction('snapshots','readwrite'),s=tx.objectStore('snapshots');function spin(){const q=s.get('current');q.onsuccess=()=>{if(window.hold)spin();};}spin();window.pendingImport=importData(data);},{schema:F.schema,events:current});
  await t.waitForFunction(()=>busy);assert(await t.locator('#review_note').isDisabled());
  const importAuditId=await t.evaluate(()=>{audit('audio_play');return exposure.at(-1).event_id;});
  await t.evaluate(()=>{window.hold=false;});await t.evaluate(()=>window.pendingImport);
  assert(await t.evaluate(id=>exposure.some(e=>e.event_id===id),importAuditId));assert((await saved(t)).exposure.some(e=>e.event_id===importAuditId));
  pass('Async import delay also freezes input and preserves in-flight exposure');
  fs.writeFileSync(path.join(out,'result.json'),JSON.stringify({status:'passed',checks,synthetic_judgments_only:true,audio_playback:false,audio_inference:false,realization_aggregation:false},null,2));
  console.log(JSON.stringify({status:'passed',checks:checks.length}));
 }finally{for(const c of contexts)await c.close();await browser.close();}
})().catch(e=>{fs.writeFileSync(path.join(out,'failure.txt'),String(e.stack));console.error(e);process.exitCode=1;});
