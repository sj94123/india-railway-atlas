'use strict';
const {chromium}=require('playwright'),fs=require('node:fs'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const {fixtureNetwork}=require('./fixture_network.cjs');
async function observe(raw,fixture=null){
 const report=JSON.parse(raw),b=await chromium.launch({headless:true});
 const evidence={candidateCommit:report.candidateCommit,bindingSha256:report.bindingSha256,machineReportSha256:crypto.createHash('sha256').update(raw).digest('hex'),status:'review-required-not-accepted',cases:[]};
 const samples=[
  ['positive',report.pairs.find(x=>x.automatic?.[0]?.status==='ok')],
  ['unresolved',report.pairs.find(x=>['attachment-unresolved','attachment-ambiguous'].includes(x.automatic?.[0]?.status))]
 ];
 try{
  for(const mobile of [false,true])for(const [kind,sample] of samples){
   const row={kind,mode:mobile?'Chromium simulated touch':'Chromium desktop',status:'missing-sample'};
   evidence.cases.push(row);
   if(!sample)continue;
   const p=await b.newPage({viewport:mobile?{width:390,height:844}:{width:1366,height:900},isMobile:mobile,hasTouch:mobile}),errors=[];
   const press=async loc=>mobile?loc.tap():loc.click();
   const openPanel=async()=>{if(await p.locator('#panel').evaluate(el=>el.classList.contains('closed')))await press(p.locator('#toggle'));};
   try{
    p.on('pageerror',e=>errors.push(e.message));await fixtureNetwork(p);await p.route('**/*overpass*/**',r=>r.abort());
    if(fixture)await p.route('**/data/**',r=>{
     const file=new URL(r.request().url()).pathname.split('/').pop(),data=fixture[file];
     return data===undefined?r.abort():r.fulfill({contentType:'application/json',body:JSON.stringify(data)});
    });
    await p.goto(process.env.ATLAS_URL,{waitUntil:'domcontentloaded',timeout:45000});
    await p.waitForFunction(()=>typeof manifest!=='undefined'&&manifest?.stationRoutingIncidence&&Array.isArray(staticStations),{},{timeout:90000});
    assert.match(await p.locator('#freshness').innerText(),fixture?/SYNTHETIC FIXTURE/:/UNPUBLISHED PROTOTYPE/);
    assert.equal(await p.evaluate(()=>manifest.stations),report.stationDenominator);
    const targets=await p.evaluate(ids=>ids.map(id=>{
     const s=staticStations.find(s=>String(s.id)===id);if(!s)throw Error('station missing in UI');
     return {id,name:stationName(s),label:stationLabel(s)};
    }),sample.stationIds);
    row.pair=[sample.a,sample.b];row.stationIds=sample.stationIds;
    // Actual station search submission and result selection, by code and name.
    for(const [i,q] of [sample.a,targets[1].name].entries()){
     await openPanel();await p.locator('#q').fill(q);await press(p.locator('#search button.primary'));
     const result=p.locator('#results button').filter({hasText:targets[i].label});
     await result.first().waitFor({state:'visible'});assert.equal(await result.count(),1);
     assert.equal(await result.textContent(),targets[i].label);await press(result);
     await p.waitForFunction(()=>!!document.querySelector('.leaflet-popup-content'));
     assert.ok((await p.locator('.leaflet-popup-content').textContent()).includes(targets[i].name));
    }
    await openPanel();await p.locator('#routeFrom').fill(sample.a);await p.locator('#routeTo').fill(targets[1].name);
    await press(p.locator('#routeForm button.primary'));
    // When multiple candidates are presented, use the actual station-choice selects.
    const choices=p.locator('#routeChoices select');
    if(await choices.count()){
     for(const [i,label] of ['Choose departure station','Choose arrival station'].entries()){
      const select=p.getByLabel(label,{exact:true});
      if(await select.count())await select.selectOption('station:'+targets[i].id);
     }
     await press(p.locator('#routeForm button.primary'));
    }
    const selected=await p.evaluate(()=>['routeFrom','routeTo'].map(k=>stationCandidates(document.getElementById(k).value).map(s=>String(s.id))));
    assert.deepEqual(selected,targets.map(x=>[x.id]));row.selectedStationIds=selected.flat();
    await p.waitForFunction(()=>/km mapped path|no straight-line substitute|Routing unsupported|Route unavailable/i.test(document.querySelector('#routeStatus').textContent),{},{timeout:90000});
    row.routeStatus=await p.locator('#routeStatus').textContent();
    row.layers=await p.evaluate(()=>routeLayer.getLayers().length);
    if(kind==='positive'){assert.match(row.routeStatus,/km mapped path/);assert(row.layers>0);}
    else{assert.match(row.routeStatus,/unresolved|ambiguous|unsupported/i);assert.equal(row.layers,0);}
    assert.deepEqual(errors,[]);row.status='observed-pass';
   }catch(e){row.status='failed';row.error=String(e);row.pageErrors=errors;}
   finally{await p.close();}
  }
 }finally{await b.close();}
 return evidence;
}
module.exports={observe};
if(require.main===module)observe(fs.readFileSync(process.env.FRESH_REPORT)).then(evidence=>{
 console.log(JSON.stringify(evidence,null,2));
 // Preserve evidence even on missing or failed cases; workflow final gate fails after upload.
 if(evidence.cases.length!==4||evidence.cases.some(x=>x.status!=='observed-pass'))process.exitCode=1;
}).catch(e=>{console.error(e);process.exitCode=1;});
