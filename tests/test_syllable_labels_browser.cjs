const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {pathToFileURL}=require('node:url');
const {chromium}=require(path.join(process.env.USERPROFILE,'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'msedge'});
 try{
  for(const [file,foundation] of [
   ['outputs/reviews/prosody_review_start_20261111/검토시작.html',false],
   ['outputs/reviews/variation_foundation_preservation_fix_20261111/탐색준비.html',true]
  ]){
   const ctx=await browser.newContext(),page=await ctx.newPage(),errors=[];
   page.on('pageerror',e=>errors.push(e.message));
   await page.goto(pathToFileURL(path.resolve(file)).href);
   if(foundation){await page.evaluate(()=>storageReady);await page.fill('#sessionReviewer','syllable_test');await page.selectOption('#sessionLayer','boundary');await page.click('#startSession');}
   await page.locator('.syllable-labels').waitFor();
   assert.match(await page.locator('.syllable-labels').innerText(),/표기 음절/);
   assert.ok(await page.locator('.syllable-labels [data-char-start]').count()>0);
   if(foundation){
    assert.equal(await page.locator('.syllable-labels [style*="background:#ffe093"]').count(),0,'boundary review must not reveal target');
    assert.equal(await page.locator('.syllable-timings').count(),0,'timed pronunciation must remain hidden during boundary review');
    await page.selectOption('#sessionLayer','segment');await page.click('#startSession');
    await page.locator('.syllable-timings').waitFor();
    assert.ok(await page.locator('.syllable-timings a[download]').count()>0);
   }else{
    await page.locator('.syllable-timings').waitFor();
    assert.ok(await page.locator('.syllable-timings tbody tr').count()>0);
    assert.ok(await page.locator('.syllable-timings a[download]').count()>0);
   }
   assert.deepEqual(errors,[]);
   await ctx.close();
   console.log('PASS rendered syllable labels:',file);
  }
  fs.writeFileSync('outputs/reviews/syllable_labels_20261114/browser_verification.json',JSON.stringify({status:'passed',views:2,isolated_profiles:true,boundary_blinding_preserved:true,audio_played:false},null,2));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
