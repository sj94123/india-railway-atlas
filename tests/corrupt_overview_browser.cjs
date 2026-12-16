'use strict';
// Full-UI diagnostic, synthetic data only. Run on the existing fixture-only
// public runner (real Leaflet 1.9.4, loopback server, no external map traffic).
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const {bindFixture}=require('./fixture_binding.cjs');
const {fixtureNetwork}=require('./fixture_network.cjs');

const tags={railway:'rail',gauge:'1676',operator:'Indian Railways',tracks:'1'};
const way=(id,y,x)=>({id,run:0,type:'way',tags,geometry:[
 {nodeId:String(id*10+1),vertexIndex:0,lat:y+.2,lon:x+.2},
 {nodeId:String(id*10+2),vertexIndex:1,lat:y+.3,lon:x+.3}
]});
const rows=[way(10,22,79),way(20,22,80),way(30,23,80)];
const resources={'stations.json':[],'overview.json':rows.map(w=>({...w,geometry:w.geometry.map(p=>[p.lat,p.lon])})),
 '22_79.json':[rows[0]],'22_80.json':[rows[1]],'23_80.json':[rows[2]]};
const manifest=bindFixture({fixture:true,prototype:true,topologySchemaVersion:2,
 generated:'2026-12-15T00:00:00Z',stations:0,cells:['22_79','22_80','23_80']},resources);
const failed='Overview verification failed; retry overview or zoom in for verified hosted tracks';
const ok='All India · zoom for selectable tracks';
const corrupt=JSON.stringify([{...resources['overview.json'][0],tags:{...tags,tracks:'2'}}]);
assert.notEqual(corrupt,JSON.stringify(resources['overview.json']));

async function run(browser,failure){
 const p=await browser.newPage({viewport:{width:1366,height:900}});
 const errors=[],requests=[],unexpected=[];
 let repaired=false;
 try{
  p.on('pageerror',e=>errors.push(e.message));
  await fixtureNetwork(p);
  await p.route('**/data/**',async r=>{
   const u=new URL(r.request().url()),name=u.pathname.split('/').pop();
   requests.push({name,search:u.search});
   if(name==='manifest.json')return r.fulfill({contentType:'application/json',body:JSON.stringify(manifest)});
   if(!Object.hasOwn(resources,name)){unexpected.push(name);return r.abort();}
   if(name==='overview.json'&&!repaired){
    if(failure==='http')return r.fulfill({status:404,contentType:'application/json',body:'{}'});
    return r.fulfill({contentType:'application/json',body:corrupt});
   }
   return r.fulfill({contentType:'application/json',body:JSON.stringify(resources[name])});
  });
  const assertOverviewOnly=()=>{
   assert.deepEqual(unexpected,[]);
   assert.deepEqual(requests.filter(x=>/^-?\d+_-?\d+\.json$/.test(x.name)),[],'marked overview must never fan out to cells');
   const overviewRequests=requests.filter(x=>x.name==='overview.json');
   assert.ok(overviewRequests.length>=1);
   for(const req of overviewRequests){
    const q=new URLSearchParams(req.search);
    assert.equal(q.get('snapshot'),manifest.restrictionResourceSetSha256);
    assert.equal(q.get('sha256'),manifest.restrictionResourceHashes['overview.json']);
   }
   return overviewRequests.length;
  };
  await p.goto(process.env.ATLAS_URL,{waitUntil:'domcontentloaded'});
  await p.waitForFunction(expected=>document.getElementById('mapstatus').textContent===expected,failed,{timeout:20000});
  assert.match(await p.locator('#freshness').innerText(),/SYNTHETIC FIXTURE/);
  assert.deepEqual(await p.evaluate(()=>({version:L.version,zoom:map.getZoom(),overview:overview.getLayers().length,local:local.getLayers().length})),
   {version:'1.9.4',zoom:5,overview:0,local:0});
  const before=assertOverviewOnly();
  // A failed hash/HTTP result must not poison the cache. Repair only the response,
  // not the manifest or snapshot identity, and use the real visible Load tracks UI.
  repaired=true;
  await p.locator('#atlasload').click();
  await p.waitForFunction(expected=>document.getElementById('mapstatus').textContent===expected,ok,{timeout:20000});
  assert.ok(assertOverviewOnly()>before,'retry must refetch verified bytes');
  assert.ok(await p.evaluate(()=>overview.getLayers().length>0),'verified overview must actually render');
  assert.deepEqual(errors,[]);
  console.log('PASS marked '+failure+' overview: visible failure, zero cell fetches, same-identity UI retry renders verified overview');
 }finally{await p.close();}
}
(async()=>{
 assert.equal(process.env.ATLAS_FIXTURE_ONLY,'1');
 assert.equal(new URL(process.env.ATLAS_URL).origin,'http://127.0.0.1:8080');
 const browser=await chromium.launch({headless:true});
 try{for(const failure of ['hash','http'])await run(browser,failure);}
 finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
