'use strict';
const {chromium}=require('playwright'),fs=require('node:fs'),assert=require('node:assert/strict');
(async()=>{
 const report=JSON.parse(fs.readFileSync(process.env.FRESH_REPORT,'utf8')),b=await chromium.launch({headless:true});
 try{
  for(const mobile of [false,true]){
   const p=await b.newPage({viewport:mobile?{width:390,height:844}:{width:1366,height:900},isMobile:mobile,hasTouch:mobile}),errors=[];
   p.on('pageerror',e=>errors.push(e.message));await p.route('**/*overpass*/**',r=>r.abort());
   await p.goto(process.env.ATLAS_URL,{waitUntil:'domcontentloaded',timeout:45000});
   await p.waitForFunction(()=>typeof manifest!=='undefined'&&manifest?.stationRoutingIncidence&&Array.isArray(staticStations),{},{timeout:90000});
   assert.match(await p.locator('#freshness').innerText(),/UNPUBLISHED PROTOTYPE/);
   assert.equal(await p.evaluate(()=>manifest.stations),report.stationDenominator);
   const sample=report.pairs.find(x=>x.automatic?.[0]?.status==='ok')||report.pairs.find(x=>x.automatic?.[0]?.status==='attachment-unresolved');
   if(sample){
    const result=await p.evaluate(async ids=>{
     const a=staticStations.find(s=>String(s.id)===ids[0]),z=staticStations.find(s=>String(s.id)===ids[1]);
     if(!a||!z)throw Error('retained station missing in UI');
     await selectRoute(a,z);return {status:document.querySelector('#routeStatus').textContent,layers:routeLayer.getLayers().length};
    },sample.stationIds);
    if(sample.automatic[0].status==='ok'){assert.match(result.status,/km mapped path/);assert(result.layers>0);}
    else{assert.match(result.status,/unresolved|provisional|unsupported/i);assert.equal(result.layers,0);}
    console.log('Fresh actual UI '+(mobile?'Chromium simulated touch':'Chromium desktop')+' '+JSON.stringify({pair:[sample.a,sample.b],...result}));
   }else console.log('No qualifying UI route sample; acceptance not established');
   assert.deepEqual(errors,[]);await p.close();
  }
 }finally{await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
