// Isolated browser context: synthetic review events never touch the user's profile.
const assert=require('node:assert/strict'),path=require('node:path'),fs=require('node:fs');
const {pathToFileURL}=require('node:url');
const {chromium}=require(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
const output=path.resolve(process.argv[2]||'outputs/reviews/variation_foundation_preservation_fix_20261111/browser_test');
fs.mkdirSync(output,{recursive:true});if(fs.existsSync(path.join(output,'browser_verification.json')))throw Error('Choose fresh output');
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'msedge'});
 try{
  const context=await browser.newContext({viewport:{width:1440,height:1000}}),page=await context.newPage(),errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.goto(pathToFileURL(path.resolve('outputs/reviews/variation_foundation_preservation_fix_20261111/탐색준비.html')).href);
  await page.evaluate(()=>storageReady);await page.fill('#sessionReviewer','synthetic_A');await page.selectOption('#sessionLayer','adjudication');await page.click('#startSession');
  assert.equal(await page.locator('#list button').count(),8);
  await page.selectOption('#pack','all');assert.equal(await page.locator('#list button').count(),808);
  await page.selectOption('#corpus','seoul');await page.selectOption('#kind','tense');assert.equal(await page.locator('#list button').count(),16);
  await page.fill('#query','ABSENT_1234');assert.equal(await page.locator('#list button').count(),0);assert.match(await page.locator('#summary').innerText(),/실현율: 미산출/);
  await page.click('#clear');assert.equal(await page.locator('#list button').count(),8);
  await page.fill('#review_note','SYNTHETIC_UI_TEST_ONLY');await page.getByRole('button',{name:'판정 저장 · 새 이력 추가',exact:true}).click();
  await page.reload();await page.evaluate(()=>storageReady);await page.fill('#sessionReviewer','synthetic_A');await page.selectOption('#sessionLayer','adjudication');await page.click('#startSession');assert.equal(await page.locator('#review_note').inputValue(),'SYNTHETIC_UI_TEST_ONLY');
  await page.selectOption('#sessionLayer','boundary');await page.click('#startSession');assert.equal(await page.locator('#review_segment').isVisible(),false);assert.equal(await page.locator('#review_note').isVisible(),false);
  assert.equal(await page.locator('mark').count(),0);assert.equal(await page.locator('#kind').isVisible(),false);
  await page.selectOption('#sessionLayer','adjudication');await page.click('#startSession');assert.equal(await page.locator('#review_note').inputValue(),'SYNTHETIC_UI_TEST_ONLY');
  const exported=await page.evaluate(async()=>JSON.parse(await readStoredRaw()));
  assert.equal(exported.events.length,1);
  const event=exported.events[0];event.sha='wrong';
  await page.locator('#import').setInputFiles({name:'invalid.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(exported))});
  await page.waitForFunction(()=>document.getElementById('notice').textContent.includes('보류'));
  assert.equal(await page.locator('#review_note').inputValue(),'SYNTHETIC_UI_TEST_ONLY');
  await page.fill('#review_note','UNSAVED');page.once('dialog',d=>d.dismiss());await page.locator('#list button').nth(1).click();assert.equal(await page.locator('#review_note').inputValue(),'UNSAVED');
  page.once('dialog',d=>d.accept());await page.selectOption('#sessionLayer','segment');await page.fill('#sessionReviewer','synthetic_B');await page.click('#startSession');
  await page.fill('#review_segment','SYNTHETIC_SECOND_RATER');await page.getByRole('button',{name:'판정 저장 · 새 이력 추가',exact:true}).click();
  const both=await page.evaluate(async()=>JSON.parse(await readStoredRaw()));assert.equal(both.events.length,2);assert.equal(new Set(both.events.map(e=>e.stream.reviewer)).size,2);
  assert(both.exposure.some(e=>e.action==='session_start'));
  const audio=page.locator('audio');await audio.evaluate(a=>a.load());await page.waitForFunction(()=>document.querySelector('audio').readyState>=1);
  const duration=await audio.evaluate(a=>a.duration);assert(duration>0);
  await page.screenshot({path:path.join(output,'browser_verification.png'),fullPage:false});
  await page.evaluate(async()=>{const db=await database;await new Promise((resolve,reject)=>{const tx=db.transaction('snapshots','readwrite');tx.objectStore('snapshots').put('CORRUPT_RAW_TEST','current');tx.oncomplete=resolve;tx.onabort=()=>reject(tx.error);});});await page.reload();await page.evaluate(()=>storageReady);assert.equal(await page.locator('#recover').isVisible(),true);assert.match(await page.locator('#blockedStatus').innerText(),/차단/);assert.equal(await page.evaluate(async()=>await readStoredRaw()),'CORRUPT_RAW_TEST');
  assert.deepEqual(errors,[]);
  fs.writeFileSync(path.join(output,'browser_verification.json'),JSON.stringify({status:'passed',design_assumptions:{isolated_browser_context:true,synthetic_annotations_only:true},pilot:8,all:808,filtered:16,empty_state:true,save_reload:true,boundary_mode_hides_stored_outcomes:true,stale_import_preserved:true,audio_metadata_loaded:true,audio_duration_seconds:duration,page_errors:errors},null,2));
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
