'use strict';
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {fixtureNetwork}=require('./fixture_network.cjs');
const {way}=require('./topology_family1.cjs');
const {bindFixture,explicitClaims}=require('./fixture_binding.cjs');
const a=way(9201,[[92010,22.7,75.85],[92011,22.7,75.86]],{name:'Synthetic north alignment',network:'IR'});
const b=way(9202,[[92020,22.70012,75.85],[92021,22.70012,75.86]],{name:'Synthetic south alignment',network:'IR'});
// Coincident geometry, different gauge: explicitly not a parallel-evidence neighbor.
const coincident=way(9203,[[92030,22.7,75.85],[92031,22.7,75.86]],{name:'Synthetic coincident alignment',gauge:'1000',network:'IR'});
const tagged={...a,tags:{...a.tags,tracks:'2'}};
const rows=[a,b];
const stations=rows.flatMap((w,i)=>w.geometry.map((q,j)=>({id:Number(q.nodeId),osm_type:'node',lat:q.lat,lon:q.lon,tags:{railway:'station',network:'IR',name:['North','South'][i]+' '+['west','east'][j],'railway:ref':[['NWA','NEA'],['SWA','SEA']][i][j]}})));
const resources={'stations.json':stations,'overview.json':rows.map(w=>({...w,geometry:w.geometry.map(q=>[q.lat,q.lon])})),'22_75.json':rows};
const manifest=bindFixture(explicitClaims({topologySchemaVersion:2,fixture:true,prototype:true,generated:'2026-01-01',stations:stations.length,cells:['22_75'],inputEvidence:{filteredInputSha256:'b'.repeat(64)}},rows,stations.map(s=>[s,String(s.id)])),resources);
const oldRed=process.env.P1_EXPECT_WRONG_ID==='1';
async function openFixture(browser){
 const p=await browser.newPage({viewport:{width:1280,height:900},hasTouch:true});
 const errors=[];p.on('pageerror',e=>errors.push(e.message));
 await fixtureNetwork(p);
 await p.route('**/data/**',r=>{
  const file=new URL(r.request().url()).pathname.split('/').pop(),value=file==='manifest.json'?manifest:(resources[file]??null);
  return value===null?r.abort():r.fulfill({contentType:'application/json',body:JSON.stringify(value)});
 });
 await p.goto(process.env.ATLAS_URL,{waitUntil:'domcontentloaded'});
 await p.waitForFunction(()=>$('mapstatus').textContent.includes('All India'));
 assert.equal(await p.evaluate(()=>L.version),'1.9.4');
 assert.match(await p.locator('#freshness').innerText(),/SYNTHETIC FIXTURE/);
 await p.evaluate(()=>{map.setView([22.7,75.855],13,{animate:false});});
 await p.waitForFunction(()=>$('mapstatus').textContent.includes('hosted OSM data')&&data.filter(w=>w.geometry).length===2);
 return {p,errors};
}
async function visiblePoints(p,expected,requireOverlap=true){
 const points=await p.evaluate(expected=>{
  const layers=local.getLayers().filter(l=>l instanceof L.Polyline),groups=[];
  let visible=[];
  for(const layer of layers){
   if(layer.options.opacity===0){
    if(!visible.length)throw Error('hit target missing visible stroke');
    groups.push({hit:layer,visible});visible=[];
   }else if(layer.options.interactive===false)visible.push(layer);
   else throw Error('unexpected local polyline');
  }
  if(visible.length||groups.length!==expected.length)throw Error('unexpected rendered stroke grouping');
  const rect=map.getContainer().getBoundingClientRect();
  return groups.flatMap((g,i)=>g.visible.map(line=>{
   if(!map.hasLayer(g.hit)||!map.hasLayer(line)||!(line._renderer instanceof L.Canvas)||!(g.hit._renderer instanceof L.Canvas))throw Error('expected registered actual canvas layers');
   const part=line._parts.find(p=>p.length>=2);if(!part)throw Error('missing projected visible stroke');
   const mid=L.point((part[0].x+part[1].x)/2,(part[0].y+part[1].y)/2);
   const c=map.layerPointToContainerPoint(mid),x=Math.round(rect.left+c.x),y=Math.round(rect.top+c.y);
   const actual=map.containerPointToLayerPoint(L.point(x-rect.left,y-rect.top));
   return {id:expected[i],x,y,ownHit:g.hit._containsPoint(actual),overlap:groups.every(q=>q.hit._containsPoint(actual)),canvas:document.elementFromPoint(x,y)?.tagName==='CANVAS'};
  }));
 },expected);
 assert.ok(points.every(q=>q.ownHit&&q.canvas),'all visible stroke centers must be actual clickable canvas points');
 if(requireOverlap)assert.ok(points.every(q=>q.overlap),'fixture must overlap every interactive hit region');
 return points;
}
async function setRows(p,rows,preserveSelection=false){
 await p.evaluate(async({rows,preserveSelection})=>{
  if(!preserveSelection)beginRailSelection();else map.closePopup();
  $('mode').value='status';data=rows;render();
  await new Promise(requestAnimationFrame);await new Promise(requestAnimationFrame);
 },{rows,preserveSelection});
 return visiblePoints(p,rows.map(w=>w.id));
}
async function selectSegment(p,q,touch=false){
 await p.evaluate(()=>{map.closePopup();});
 if(touch)await p.touchscreen.tap(q.x,q.y);else await p.mouse.click(q.x,q.y);
 const popup=p.locator('.leaflet-popup-content').filter({hasText:'Mapped railway segment'});
 await popup.waitFor({timeout:5000});
 const actual=await p.evaluate(()=>selected?.e.id);
 const source=[a,b,coincident].find(w=>w.id===actual);
 assert.ok(source,'click did not select a known fixture way');
 assert.ok((await popup.innerText()).includes(source.tags.name),'popup identity must agree with selected feature');
 return actual;
}
async function denseDiagnostic(browser){
 // Real retained regional snapshot from checked-out server, no synthetic replacement.
 const p=await browser.newPage({viewport:{width:1280,height:900}});
 const errors=[];p.on('pageerror',e=>errors.push(e.message));
 try{
  await fixtureNetwork(p);
  await p.goto(process.env.ATLAS_URL,{waitUntil:'domcontentloaded'});
  await p.waitForFunction(()=>$('mapstatus').textContent.includes('All India'));
  await p.evaluate(()=>{map.setView([19.076,72.8777],12,{animate:false});});
  await p.waitForFunction(()=>$('mapstatus').textContent.includes('hosted OSM data')&&railHitTargets.length>0);
  await p.locator('#tapMode').selectOption('segment');
  const setup=await p.evaluate(()=>{
   const count=railHitTargets.length;
   const active=railHitTargets.filter(t=>map.hasLayer(t.hit)).length;
   const samples=[],rect=map.getContainer().getBoundingClientRect();
   for(const t of railHitTargets){
    for(const line of t.visible){
     for(const part of line._parts){
      if(part.length<2)continue;
      const mid=L.point((part[0].x+part[1].x)/2,(part[0].y+part[1].y)/2);
      const c=map.layerPointToContainerPoint(mid),x=Math.round(rect.left+c.x),y=Math.round(rect.top+c.y);
      if(document.elementFromPoint(x,y)?.tagName==='CANVAS'&&samples.every(q=>Math.hypot(x-q.x,y-q.y)>20))samples.push({x,y});
      if(samples.length>=20)break;
     }
     if(samples.length>=20)break;
    }
    if(samples.length>=20)break;
   }
   window.p1ResolverTimings=[];
   const original=nearestVisibleRail;
   nearestVisibleRail=(point,targets)=>{
    const start=performance.now(),result=original(point,targets);
    window.p1ResolverTimings.push({ms:performance.now()-start,targets:targets.length});
    return result;
   };
   return {count,active,samples};
  });
  assert.equal(setup.count,setup.active,'registry must contain only currently rendered local targets');
  assert.ok(setup.samples.length>=5,'dense diagnostic needs at least five visible sample locations');
  for(const q of setup.samples){await p.evaluate(()=>{map.closePopup();});await p.mouse.click(q.x,q.y);}
  const timings=await p.evaluate(()=>window.p1ResolverTimings);
  assert.ok(timings.length>=5,'actual clicks must execute resolver');
  assert.ok(timings.every(t=>Number.isFinite(t.ms)&&t.ms>=0&&t.targets===setup.count));
  const ms=timings.map(t=>t.ms).sort((a,b)=>a-b);
  console.log('P1_DENSE_RESOLVER_DIAGNOSTIC',JSON.stringify({region:'Mumbai retained local data',targetCount:setup.count,samples:ms.length,medianMs:ms[Math.floor(ms.length/2)],p95Ms:ms[Math.ceil(ms.length*.95)-1],maxMs:ms.at(-1)}));
  assert.deepEqual(errors,[]);
 }finally{await p.close();}
}
(async()=>{
 const browser=await chromium.launch({headless:true});
 try{
  const {p,errors}=await openFixture(browser);
  await p.locator('#tapMode').selectOption('segment');
  const wrong=[];
  for(const rows of [[a,b],[b,a]]){
   const points=await setRows(p,rows);
   assert.equal(points.length,2);
   assert.notEqual(points[0].y,points[1].y,'actual visible stroke centers must be distinct');
   for(const q of points){
    const got=await selectSegment(p,q);
    if(got!==q.id)wrong.push({expected:q.id,actual:got,order:rows.map(w=>w.id)});
   }
  }
  assert.deepEqual(errors,[]);
  if(oldRed){
   assert.ok(wrong.length>0,'frozen old source must reproduce WRONG identity, not just setup failure');
   console.log('EXPECTED_OLD_WRONG_ID',JSON.stringify(wrong));
   return;
  }
  assert.deepEqual(wrong,[],'new candidate must select every nearest visible feature in both draw orders');
  let points=await setRows(p,[a,b]);
  for(const q of points)assert.equal(await selectSegment(p,q,true),q.id,'simulated touchscreen nearest visible identity');
  points=await setRows(p,[tagged]);
  assert.equal(points.length,2,'one tagged way should render two separate strokes');
  assert.notEqual(points[0].y,points[1].y);
  for(const q of points)assert.equal(await selectSegment(p,q),a.id,'multiple strokes of one feature are not multiple identities');
  assert.equal(await p.evaluate(()=>selected?.e.id),a.id);
  points=await setRows(p,[a,coincident],true);
  assert.deepEqual([points[0].x,points[0].y],[points[1].x,points[1].y]);
  assert.equal(await p.evaluate(()=>selected?.e.id),a.id,'prior selection must exist before ambiguity');
  await p.mouse.click(points[0].x,points[0].y);
  assert.equal(await p.evaluate(()=>selected?.e.id??null),null,'coincident distinct identities must clear prior selection');
  assert.equal(await p.evaluate(()=>highlight.getLayers().length),0);
  assert.equal(await p.evaluate(()=>routeLayer.getLayers().length),0);
  assert.match(await p.locator('#mapstatus').innerText(),/Overlapping mapped tracks/);
  assert.equal(await p.locator('.leaflet-popup-content').count(),0);
  // Positive real section route on the network-bound synthetic fixture. No mocked topology.
  await p.locator('#tapMode').selectOption('section');
  points=await setRows(p,[b,a]);
  for(const q of points){
   await p.evaluate(()=>{map.closePopup();});
   await p.mouse.click(q.x,q.y);
   await p.locator('.leaflet-popup-content').filter({hasText:'Clicked-edge mapped station section'}).waitFor({timeout:10000});
   const expected=[a,b].find(w=>w.id===q.id),label=q.id===a.id?'North':'South';
   const path=await p.evaluate(()=>routeLayer.getLayers()[0].getLatLngs().map(q=>[q.lat,q.lng]));
   assert.deepEqual(path.length===2&&path[0][1]>path[1][1]?path.slice().reverse():path,expected.geometry.map(q=>[q.lat,q.lon]),'section path must use raw node coordinates of selected underlying way');
   assert.match(await p.locator('#routeStatus').innerText(),new RegExp(label+' (?:west|east) – '+label+' (?:west|east)'));
  }
  await p.locator('#atlasclear').click();
  assert.equal(await p.evaluate(()=>selected),null);
  assert.equal(await p.evaluate(()=>routeLayer.getLayers().length),0);
  assert.equal(await p.evaluate(()=>railHitTargets.length),2,'selection clear preserves rendered targets');
  await p.locator('#tapMode').selectOption('segment');
  // Force zoom/pan lifecycle with a stale fixture-only way; real snapshot reload must replace it.
  await setRows(p,[a,coincident]);
  const old=await p.evaluate(()=>{const n=loadGeneration;map.setView([22.701,75.855],14,{animate:false});return n;});
  await p.waitForFunction(n=>loadGeneration>n&&data.filter(w=>w.geometry).map(w=>w.id).sort().join(',')==='9201,9202'&&railHitTargets.length===2&&railHitTargets.every(t=>map.hasLayer(t.hit)),old);
  await p.evaluate(async()=>{await new Promise(requestAnimationFrame);await new Promise(requestAnimationFrame);});
  points=await visiblePoints(p,await p.evaluate(()=>data.filter(w=>w.geometry).map(w=>w.id)));
  for(const q of points)assert.equal(await selectSegment(p,q),q.id,'selection after zoom/pan reload');
  await p.locator('#clear').click();
  assert.equal(await p.evaluate(()=>railHitTargets.length),0);
  assert.equal(await p.evaluate(()=>local.getLayers().length),0);
  await p.locator('#atlasload').click();
  await p.waitForFunction(()=>railHitTargets.length===2&&railHitTargets.every(t=>map.hasLayer(t.hit)));
  await p.evaluate(()=>{map.setView([22.5,80],5,{animate:false});});
  await p.waitForFunction(()=>$('mapstatus').textContent.includes('All India')&&railHitTargets.length===0&&local.getLayers().length===0);
  assert.deepEqual(errors,[]);
  await p.close();
  await denseDiagnostic(browser);
  console.log('PASS actual visible-stroke identity, ambiguity, multi-stroke, raw synthetic section, simulated touch and target lifecycle (Chromium; not native Safari or nationwide acceptance)');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
