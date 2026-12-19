'use strict';
// Separate synthetic network/browser UI test, NOT native Safari or actual-data routing evidence.
// ATLAS_URL=http://127.0.0.1:8080/ ATLAS_FIXTURE_ONLY=1 node tests/tools_accessibility_browser.cjs
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const {fixtureNetwork}=require('./fixture_network.cjs');
assert.equal(process.env.ATLAS_URL,'http://127.0.0.1:8080/');
assert.equal(process.env.ATLAS_FIXTURE_ONLY,'1');
(async()=>{
 const browser=await chromium.launch({headless:true});
 try{
  const p=await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true,serviceWorkers:'block'});
  const errors=[];p.on('pageerror',e=>errors.push(e.message));
  await fixtureNetwork(p);await p.goto(process.env.ATLAS_URL);
  const toggle=p.locator('#toggle'),panel=p.locator('#panel');
  assert.equal(await toggle.getAttribute('aria-controls'),'panel');
  assert.equal(await toggle.getAttribute('aria-expanded'),'false');
  assert.equal(await panel.isVisible(),false);
  await toggle.focus();await toggle.press('Enter');
  assert.equal(await toggle.getAttribute('aria-expanded'),'true');
  const q=p.getByRole('textbox',{name:'Station name or code',exact:true});
  assert.equal(await q.evaluate(e=>document.activeElement===e),true);
  for(const [id,name] of [['q','Station name or code'],['routeFrom','From station'],['routeTo','To station'],['style','Railway map layer'],['mode','Track display mode']]){
   const el=p.locator('#'+id);
   assert.equal(await el.evaluate(e=>e.labels.length),1);
   assert.equal(await p.locator('label[for="'+id+'"]').innerText(),name);
  }
  await q.press('Escape');
  assert.equal(await panel.isVisible(),false);
  assert.equal(await toggle.getAttribute('aria-expanded'),'false');
  assert.equal(await toggle.evaluate(e=>document.activeElement===e),true);
  await toggle.tap();
  assert.equal(await panel.isVisible(),true);
  assert.equal(await q.evaluate(e=>document.activeElement===e),false,'touch open should not force keyboard');
  const measure=p.locator('#measure');
  await measure.tap();
  assert.equal(await measure.textContent(),'Finish measuring');
  assert.equal(await panel.isVisible(),false);
  assert.equal(await toggle.getAttribute('aria-expanded'),'false');
  assert.equal(await toggle.evaluate(e=>document.activeElement===e),true);
  await toggle.tap();
  assert.equal(await panel.isVisible(),true);
  assert.equal(await toggle.getAttribute('aria-expanded'),'true');
  assert.equal(await measure.textContent(),'Finish measuring');
  await measure.tap();
  assert.equal(await measure.textContent(),'Start measuring');
  assert.equal(await panel.isVisible(),true);
  await toggle.tap();
  assert.equal(await panel.isVisible(),false);
  await p.setViewportSize({width:900,height:844});
  await panel.waitFor({state:'visible'});
  await p.waitForFunction(()=>document.querySelector('#toggle').getAttribute('aria-expanded')==='true'&&document.activeElement===document.querySelector('#q'));
  assert.equal(await toggle.getAttribute('aria-expanded'),'true');
  assert.equal(await q.evaluate(e=>document.activeElement===e),true,'desktop resize restores focus from hidden toggle');
  await p.setViewportSize({width:390,height:844});
  await panel.waitFor({state:'hidden'});
  await p.waitForFunction(()=>document.querySelector('#toggle').getAttribute('aria-expanded')==='false'&&document.activeElement===document.querySelector('#toggle'));
  assert.equal(await toggle.getAttribute('aria-expanded'),'false');
  assert.equal(await toggle.evaluate(e=>document.activeElement===e),true);
  assert.deepEqual(errors,[]);
  console.log('TOOLS_ACCESSIBILITY_PASS (Chromium simulated touch only)');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
