'use strict';
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const {fixtureNetwork}=require('./fixture_network.cjs');
const origin='http://127.0.0.1:8080';
assert.equal(process.env.ATLAS_URL,origin+'/');
assert.equal(process.env.ATLAS_FIXTURE_ONLY,'1');
async function attribution(p) {
 const link=p.locator('.leaflet-control-attribution a[href="https://www.openstreetmap.org/copyright"]');
 assert.equal(await link.count(),1);
 assert.match(await link.innerText(),/OpenStreetMap contributors/);
 assert.equal(await link.isVisible(),true);
 assert.equal(await link.evaluate(el=>{
  const r=el.getBoundingClientRect();
  const hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
  return r.width>0&&r.height>0&&!!hit&&(hit===el||el.contains(hit));
 }),true,'attribution must not be covered');
}
(async()=>{
 const browser=await chromium.launch({headless:true});
 try {
  for(const mobile of [false,true]){
   const p=await browser.newPage({viewport:mobile?{width:390,height:844}:{width:1280,height:900},isMobile:mobile,hasTouch:mobile,serviceWorkers:'block'});
   const requests=[],errors=[];
   p.on('pageerror',e=>errors.push(e.message));
   p.on('request',r=>{
    const u=new URL(r.url());
    if(u.hostname==='basemaps.cartocdn.com'||u.hostname==='tile.openstreetmap.org')requests.push(u);
   });
   try{
    await fixtureNetwork(p);
    await p.goto(process.env.ATLAS_URL,{waitUntil:'load'});
    await p.waitForFunction(()=>document.querySelector('#mapstatus').textContent.includes('All India')&&overview.getLayers().length>0&&!!staticStations);
    const base=p.locator('#base'),panel=p.locator('#panel'),toggle=p.locator('#toggle');
    assert.equal(await base.inputValue(),'none');
    assert.deepEqual(await base.locator('option').evaluateAll(es=>es.map(e=>e.value)),['none','osm']);
    assert.equal(await p.evaluate(()=>background===null&&!map.hasLayer(osm)),true);
    assert.equal(requests.length,0,'no tile requests at first navigation');
    if(mobile)assert.equal(await panel.isVisible(),false);
    await attribution(p);
    if(mobile)await toggle.tap();
    assert.equal(await p.getByRole('textbox',{name:'Station name or code',exact:true}).count(),1);
    await base.selectOption('osm');
    await p.waitForFunction(()=>background===osm&&map.hasLayer(osm)&&!osm.isLoading()&&Object.keys(osm._tiles).length>0);
    assert.ok(requests.length>0,'Street opt-in must request intercepted tiles');
    assert.ok(requests.every(u=>{const [empty,z,x,y,...extra]=u.pathname.split('/');return u.hostname==='tile.openstreetmap.org'&&empty===''&&extra.length===0&&/^[0-9]+$/.test(z)&&/^[0-9]+$/.test(x)&&/^[0-9]+[.]png$/.test(y);}));
    if(mobile)await toggle.tap();
    await attribution(p);
    if(mobile)await toggle.tap();
    await base.selectOption('none');
    assert.equal(await p.evaluate(()=>background===null&&!map.hasLayer(osm)),true);
    assert.equal(await p.locator('.leaflet-tile-pane img').count(),0);
    const before=requests.length;
    const input=p.getByRole('textbox',{name:'Station name or code',exact:true});
    await input.fill('INDB');await input.press('Enter');
    const item=p.locator('#results button').filter({hasText:/INDB|Indore/i}).first();
    await item.waitFor({timeout:10000});
    if(mobile)await item.tap();else await item.click();
    await p.waitForFunction(()=>document.querySelector('#mapstatus').textContent.includes('hosted OSM data')&&data.some(e=>e.geometry?.length>1));
    assert.equal(requests.length,before,'no tile requests after removal and region navigation');
    if(mobile)assert.equal(await panel.isVisible(),false);
    await attribution(p);
    assert.deepEqual(errors,[]);
    console.log('BASEMAP_REPAIR_PASS',JSON.stringify({mobile,interceptedStreetRequests:before,initialTiles:0,afterRemovalTiles:0,scope:'local Chromium, simulated touch; no live tile or native Safari acceptance'}));
   }finally{await p.close();}
  }
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
