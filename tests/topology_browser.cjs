const {chromium}=require('playwright');
const {fixtureNetwork}=require('./fixture_network.cjs');
const assert=require('node:assert/strict');
const {selectionFixture,sectionFixture,observeRemote}=require('./selection_fixtures.cjs');
const {sectionCaseFixtures,expansionFixtures}=require('./section_expansion_fixtures.cjs');
const pt=(id,lat,lon,vertexIndex)=>({nodeId:String(id),lat,lon,vertexIndex});
const way=(id,points,tags={},run=0)=>({id,run,type:'way',tags:{railway:'rail',gauge:'1676',...tags},geometry:points.map((p,i)=>pt(...p,run+i))});
const a=[101,22.70,75.85],b=[102,22.70,75.86],c=[103,22.71,75.86],d=[104,22.71,75.88];
const station=(p,ref)=>({id:p[0],osm_type:'node',lat:p[1],lon:p[2],tags:{railway:'station',network:'IR',name:ref,'railway:ref':ref}});
(async()=>{
 const browser=await chromium.launch({headless:true});
 const p=await browser.newPage({viewport:{width:1280,height:900}});
 await fixtureNetwork(p);
 const errors=[];p.on('pageerror',e=>errors.push(e.message));
 const {stations,main,lifecycleRows,rows,manifest,resources}=require('./topology_family1.cjs');
 try{
  await p.route('**/data/**',r=>{
   const file=new URL(r.request().url()).pathname.split('/').pop();
   const data=file==='manifest.json'?manifest:(resources[file]??null);
   return data===null?r.abort():r.fulfill({contentType:'application/json',body:JSON.stringify(data)});
  });
  await p.goto(process.env.ATLAS_URL,{waitUntil:'domcontentloaded'});
  await p.waitForFunction(()=>document.querySelector('#mapstatus').textContent.includes('All India'));
  assert.match(await p.locator('#freshness').innerText(),/SYNTHETIC FIXTURE/);
  assert.doesNotMatch(await p.locator('#legend').innerText(),/Legacy overview/);
  const actualOverview=await p.evaluate(()=>overview.getLayers().map(l=>({color:l.options.color,dash:l.options.dashArray||null,weight:l.options.weight})));for(const [color,dash] of [['#8a8a8a',null],['#d43b23','8 5'],['#8d42a1','2 6']])assert.ok(actualOverview.some(s=>s.color===color&&s.dash===dash&&s.weight===1.5),JSON.stringify(actualOverview));
  await p.evaluate(()=>map.setView([22.705,75.855],13,{animate:false}));await p.waitForFunction(()=>$('mapstatus').textContent.includes('hosted OSM data'));
  const localLifecycle=await p.evaluate(()=>data.filter(w=>[31,32,33].includes(w.id)).sort((a,b)=>a.id-b.id).map(w=>({id:w.id,state:visualSymbol(w).state,color:visualSymbol(w).c,dash:visualSymbol(w).dash,tagged:visualSymbol(w).tagged})));assert.deepEqual(localLifecycle,[{id:31,state:'disused',color:'#8a8a8a',dash:null,tagged:null},{id:32,state:'construction',color:'#d43b23',dash:'8 5',tagged:null},{id:33,state:'proposed',color:'#8d42a1',dash:'2 6',tagged:null}]);
  console.log('PASS v2 overview and local lifecycle styling from same fixture source rows');
  await p.locator('#routeFrom').fill('G');await p.locator('#routeTo').fill('JBP');await p.locator('#routeForm button.primary').click();
  await p.waitForFunction(()=>document.querySelector('#routeStatus').textContent.includes('km mapped path'));
  const path=await p.evaluate(()=>routeLayer.getLayers()[0].getLatLngs().map(q=>[q.lat,q.lng]));
  assert.deepEqual(path,[a,b,c,d].map(q=>q.slice(1)));
  assert.match(await p.locator('#routeStatus').innerText(),/OSM explicit stop-area node/);
  assert.match(await p.locator('#routeStatus').innerText(),/network tags unverified on part of path/);
  await p.locator('#atlasclear').click();assert.equal(await p.evaluate(()=>routeLayer.getLayers().length),0);
  const result=await p.evaluate(({main,a,b,c,d,stations,manifest})=>{
   const route=(ways,ss=stations,m=manifest)=>AtlasTopology.route(ways,ss[0],ss[1],{manifest:m});
   const endpointVariant=(id,inc)=>({...manifest,stationRoutingIncidence:{...manifest.stationRoutingIncidence,nodes:{...manifest.stationRoutingIncidence.nodes,[id]:inc}}});
   const make=(id,points,tags={},run=0)=>({id,run,tags:{railway:'rail',gauge:'1676',...tags},geometry:points.map((q,i)=>({nodeId:String(q[0]),lat:q[1],lon:q[2],vertexIndex:run+i}))});
   const disconnected=[main[0],make(11,[[999,b[1],b[2]],c]),main[2]];
   const badGauge=[main[0],make(11,[b,c],{gauge:''}),make(12,[c,d],{gauge:'1000',network:'IR'})];
   const narrow=endpointVariant('104',[{wayId:12,nodeIndex:1,previousNode:'103',nextNode:null,tags:{railway:'rail',gauge:'1000',network:'IR'}}]);
   const split=endpointVariant('104',[{wayId:10,nodeIndex:4,previousNode:'103',nextNode:null,tags:{railway:'rail',gauge:'1676',network:'IR'}}]);
   const networkCases={};for(const tags of [{network:'Delhi Metro'},{operator:'Pakistan Railways'},{network:'IR',operator:'DFCCIL'},{network:'IR',operator:'Mumbai Suburban'}])networkCases[JSON.stringify(tags)]=route([main[0],make(11,[b,c],tags),main[2]]).status;
   const unknownNetwork=route(main).unknownNetwork;
   const ambiguous={id:'osm-way-9',osm_type:'way',lat:a[1],lon:a[2],tags:{railway:'station'}};
   let mixed=false,conflict=false;
   try{route([main[0],{...main[1],geometry:[...main[1].geometry.slice(0,1),null]}])}catch{mixed=true}
   try{route([main[0],make(10,[a,c]),...main.slice(1)])}catch{conflict=true}
   return {disconnected:route(disconnected).status,badGauge:route(badGauge,stations,narrow).status,siding:route([main[0],make(11,[b,c],{service:'siding'}),main[2]]).status,lifecycle:route([main[0],make(11,[b,c],{'disused:railway':'rail'}),main[2]]).status,duplicate:route([...main,main[0]]).points,ambiguous:route([...main,make(99,[[901,a[1],a[2]],[902,a[1]-.01,a[2]]])],[ambiguous,stations[1]]).status,split:route([make(10,[a,b],{network:'IR'}),make(10,[c,d],{network:'IR'},3)],stations,split).status,unmarked:AtlasTopology.route(main,...stations).status,mixed,conflict,networkCases,unknownNetwork};
  },{main,a,b,c,d,stations,manifest});
  assert.equal(result.unmarked,'restriction-evidence-unverified');
  assert.deepEqual(result.duplicate,path);for(const k of ['disconnected','badGauge','siding','lifecycle','split'])assert.equal(result[k],'no-path',k);
  assert.equal(result.ambiguous,'attachment-unresolved');assert.ok(result.mixed&&result.conflict);
  assert.deepEqual(Object.values(result.networkCases),['no-path','no-path','no-path','ok']);assert.equal(result.unknownNetwork,true);
  const lifecycle=await p.evaluate(({main,a,b,c,d,stations,manifest})=>{
   const cases=[
    [{disused:'yes'},'disused'],[{abandoned:'yes'},'abandoned'],
    [{'proposed:railway':'rail'},'proposed'],[{construction:'rail'},'construction'],
    [{railway:'construction',construction:'rail'},'construction'],
    [{railway:'narrow_gauge'},'operational'],[{disused:' NO ',abandoned:'false',construction:'0'},'operational'],
    [{construction:'minor'},'unknown'],[{disused:'yes',proposed:'rail'},'unknown'],
    [{railway:'construction',construction:'no'},'unknown'],
    [{railway:'rail','construction:railway':'narrow_gauge'},'unknown'],
    [{railway:'construction',construction:'subway'},'unknown']
   ];
   const results=cases.map(([tags,expected])=>{
    const middle={...main[1],tags:{...main[1].tags,...tags}};
    const ways=[main[0],middle,main[2]];
    return {expected,state:AtlasTopology.lifecycle(middle.tags),route:AtlasTopology.route(ways,...stations,{manifest}).status};
   });
   const active={...main[0],tags:{railway:'rail',gauge:'1676'}};
   const adjacent=(id,tags)=>({...active,id,tags:{...active.tags,...tags},geometry:active.geometry.map(q=>({...q,lat:q.lat+.0001}))});
   const inactive=adjacent(90,{'proposed:railway':'rail'}),abandoned=adjacent(91,{abandoned:'yes'}),building=adjacent(92,{construction:'rail'});
   const evidence=parallelEvidence([active,inactive,abandoned,building]);
   return {results,operational:evidence.get(featureKey(active)).operational,construction:evidence.get(featureKey(active)).construction,excluded:!evidence.has(featureKey(inactive))&&!evidence.has(featureKey(abandoned)),warning:gradeWarning({detail:'grade-incidence-incomplete'}),conflict:gradeWarning({gradeConflicts:{nodes:['1']}})};
  },{main,a,b,c,d,stations,manifest});
  for(const x of lifecycle.results){assert.equal(x.state,x.expected);assert.equal(x.route,x.expected==='operational'?'ok':'no-path',JSON.stringify(x));}
  assert.equal(lifecycle.operational,1);assert.equal(lifecycle.construction,1);assert.ok(lifecycle.excluded);
  assert.match(lifecycle.warning,/Grade incidence evidence incomplete/);assert.match(lifecycle.conflict,/Conflicting bridge\/tunnel/);
  // Six complete real OSM way runs from #51 artifact 16661993277, Dec 11 2026
  // Geofabrik India. OSM contributors, ODbL (https://www.openstreetmap.org/copyright).
  // ZIP SHA256 d5b535ab407cf4bba4a3a019de55c0573525b5ae7a549b33933fd25aafd09455.
  // Binding SHA256 64da1bd9c394c1ac14f938ef4d91860a926fff35d314578d8a313cfd650bf61b.
  // All run=0; vertex indices restored from order. Synthetic test anchors
  // on real vertices are not actual station records.
  const {runGradeAdaptive}=require('./browser_grade_adaptive.cjs');
  const adaptiveChecks=await p.evaluate(runGradeAdaptive);
  assert.equal(adaptiveChecks.length,9);for(const name of adaptiveChecks)console.log('PASS browser graph: '+name);
  const expanded=await p.evaluate(async({old,coherent,capped,stations,oldRows})=>{
   const run=async(f,limit=48)=>{let calls=[];const r=await AtlasTopology.loadRoute(f.manifest,...stations,async k=>{calls.push(k);return f.tiles[k]},{limit});return {status:r.status,calls,points:r.points,loaded:r.loaded};};
   return {old:await run(old),oldFull:AtlasTopology.route(oldRows,...stations,{manifest:old.manifest}).points,coherent:await run(coherent),shortCap:await run(coherent,8),capped:await run(capped)};
  },expansionFixtures());
  assert.equal(expanded.old.status,'attachment-unresolved');assert.deepEqual(expanded.old.calls,Array.from({length:8},(_,i)=>'22_'+(75+i)));assert.deepEqual(expanded.oldFull,path);
  assert.equal(expanded.coherent.status,'ok');assert.deepEqual(expanded.coherent.points,[[22.7,75.85],[22.7,83.1],[22.71,83.1],[22.71,75.88]]);assert.deepEqual(expanded.coherent.calls,Array.from({length:9},(_,i)=>'22_'+(75+i)));
  assert.equal(expanded.shortCap.status,'incomplete');assert.equal(expanded.shortCap.loaded,8);assert.equal(expanded.capped.status,'incomplete');assert.equal(expanded.capped.loaded,48);assert.equal(new Set(expanded.capped.calls).size,48);assert.equal(expanded.capped.calls.length,48);
  const {checkP1Rendered}=require('./p1_rendered.cjs');
  await checkP1Rendered(p);
  await p.evaluate(()=>map.setView([22.7,75.855],13));
  await p.waitForFunction(()=>document.querySelector('#mapstatus').textContent.includes('hosted OSM data'));
  // Actual clicked-edge section and existing operational project reference.
  await p.locator('#tapMode').selectOption('section');
  const tap=await p.evaluate(()=>{const q=map.latLngToContainerPoint([22.7,75.855]),rect=map.getContainer().getBoundingClientRect();return {x:q.x+rect.left,y:q.y+rect.top}});
  await p.mouse.click(tap.x,tap.y);
  
  await p.locator('.leaflet-popup-content').filter({hasText:'Clicked-edge mapped station section'}).waitFor();
  assert.match(await p.locator('#routeStatus').innerText(),/km mapped section/);
  assert.deepEqual(await p.evaluate(()=>routeLayer.getLayers()[0].getLatLngs().map(q=>[q.lat,q.lng])),path);
  await p.locator('#tapMode').selectOption('segment');
  await p.mouse.click(tap.x,tap.y);
  await p.locator('.leaflet-popup-content').filter({hasText:'Mapped railway segment'}).waitFor();
  assert.equal(await p.evaluate(()=>routeLayer.getLayers().length),0);
  const sectionCases=await p.evaluate(({cases,point})=>{
   const out=Object.fromEntries(Object.entries(cases).map(([k,f])=>[k,AtlasTopology.section(f.rows,f.ss,f.clicked,point,f.manifest)]));
   return {...out,gauge:out.gauge.status,dead:out.dead.status,ambiguous:out.ambiguous.status,missing:out.missing.status};
  },sectionCaseFixtures());
  assert.deepEqual(sectionCases.bypass.points,path);assert.equal(sectionCases.bypass.edgeId,'10:0:0');
  assert.deepEqual(sectionCases.run.points,path);assert.equal(sectionCases.run.edgeId,'10:0:0');
  assert.notEqual(sectionCases.gauge,'ok');assert.notEqual(sectionCases.dead,'ok');assert.notEqual(sectionCases.ambiguous,'ok');assert.equal(sectionCases.missing,'clicked-edge-unavailable');
  const incomplete=await p.evaluate(async({main,stations,manifest})=>AtlasTopology.loadSection(manifest,stations,main[0],{lat:22.7,lon:75.855},async()=>main,{limit:0}),{main,stations,manifest});
  assert.equal(incomplete.status,'incomplete');
  // Actual project list action; G/JBP are deliberately synthetic fixture endpoints.
  await p.evaluate(()=>document.querySelector('[data-corridor="12"]').click());
  await p.waitForFunction(()=>document.querySelector('#projectMapStatus').textContent.includes('existing railway reference'));
  assert.match(await p.locator('#projectMapStatus').innerText(),/construction alignment not verified/);
  assert.deepEqual(await p.evaluate(()=>projectCorridorLayer.getLayers()[0].getLatLngs().map(q=>[q.lat,q.lng])),path);
  await p.locator('#atlasclear').click();assert.equal(await p.evaluate(()=>projectCorridorLayer.getLayers().length),0);

 // Fresh browser pages isolate cache and preserve actual fetch, graph and click handlers.
 async function failedSelection({localRows=main,ss=stations,remote='none',action,expected}){
  const page=await browser.newPage({viewport:{width:1280,height:900}});
  await fixtureNetwork(page);
  const pageErrors=[];page.on('pageerror',e=>pageErrors.push(e.message));
  let release,remoteStarted,started=false;
  const gate=new Promise(resolve=>{release=resolve});
  const remoteObserved=new Promise(resolve=>{remoteStarted=resolve});
  const fixture=sectionFixture(localRows,ss,remote);
  try{
   await page.route('**/data/**',async r=>{
    const file=new URL(r.request().url()).pathname.split('/').pop();
    if(file==='22_76.json'){
     started=true;remoteStarted();
     if(remote==='missing')return r.fulfill({status:503,body:'fixture unavailable'});
     if(remote==='pending')await gate;
     return r.fulfill({contentType:'application/json',body:JSON.stringify(fixture.resources[file])});
    }
    const value=file==='manifest.json'?fixture.manifest:(fixture.resources[file]??null);
    return value===null?r.abort():r.fulfill({contentType:'application/json',body:JSON.stringify(value)});
   });
   await page.goto(process.env.ATLAS_URL,{waitUntil:'domcontentloaded'});
   await page.waitForFunction(()=>document.querySelector('#mapstatus').textContent.includes('All India'));
   await page.evaluate(()=>map.setView([22.71,75.86],14,{animate:false}));
   await page.waitForFunction(()=>document.querySelector('#mapstatus').textContent.includes('hosted OSM data'));
   assert.equal(started,false,'remote fixture must not be prefetched by viewport load');
   // Observe real async handler completion without substituting its implementation.
   await page.evaluate(()=>{
    window.sectionTasks=[];window.projectTasks=[];
    const sectionHandler=selectTappedSection,projectHandler=traceTopologyProject;
    selectTappedSection=(...args)=>{const task=sectionHandler(...args);window.sectionTasks.push(task);return task};
    traceTopologyProject=(...args)=>{const task=projectHandler(...args);window.projectTasks.push(task);return task};
   });
   await page.locator('#tapMode').selectOption('section');
   const clickTrack=async(lat=22.7,lon=75.855)=>{
    const q=await page.evaluate(([lat,lon])=>{const p=map.latLngToContainerPoint([lat,lon]),r=map.getContainer().getBoundingClientRect();return {x:p.x+r.left,y:p.y+r.top}},[lat,lon]);
    await page.mouse.click(q.x,q.y);
   };
   const waitTasks=async(kind,n)=>{
    await page.waitForFunction(([kind,n])=>window[kind].length===n,[kind,n]);
    await page.evaluate(kind=>Promise.all(window[kind]),kind);
   };
   const noFull=async()=>{
    assert.equal(await page.evaluate(()=>routeLayer.getLayers().length),0);
    assert.equal(await page.evaluate(()=>projectCorridorLayer.getLayers().length),0);
    assert.doesNotMatch(await page.locator('#routeStatus').innerText(),/km mapped (?:section|path)/);
    assert.equal(await page.locator('.leaflet-popup-content').filter({hasText:'Clicked-edge mapped station section'}).count(),0);
   };
   if(action==='project-cancel'){
    await page.evaluate(()=>document.querySelector('[data-corridor="12"]').click());
    await page.waitForFunction(()=>window.projectTasks.length===1);
    await page.waitForFunction(()=>document.querySelector('#projectMapStatus').textContent.includes('Tracing existing'));
    await observeRemote(remoteObserved);assert.equal(started,true);
    // Mode change is a real selection action, cancelling the prior corridor.
    await page.locator('#tapMode').selectOption('segment');
    release();await waitTasks('projectTasks',1);
    assert.match(await page.locator('#projectMapStatus').innerText(),/corridor cleared/i);
    await noFull();
   }else{
    await clickTrack();await page.waitForFunction(()=>window.sectionTasks.length===1);
    if(remote==='pending'){
     await page.waitForFunction(()=>document.querySelector('#routeStatus').textContent.includes('Tracing clicked-edge'));
     await observeRemote(remoteObserved);assert.equal(started,true);
     if(action==='new-click'){
      await clickTrack(22.72,75.855);
      await page.waitForFunction(()=>window.sectionTasks.length===2);
     }else if(action==='reset')await page.locator('#routeReset').click();
     else await page.locator('#atlasclear').click();
     release();await waitTasks('sectionTasks',action==='new-click'?2:1);
    }else await waitTasks('sectionTasks',1);
    await noFull();
    if(expected){
     assert.match(await page.locator('#routeStatus').innerText(),expected);
     await page.locator('.leaflet-popup-content').filter({hasText:'Mapped railway segment'}).waitFor();
    }else{
     assert.match(await page.locator('#routeStatus').innerText(),/Enter two exact station/);
     assert.equal(await page.locator('.leaflet-popup-content').count(),0);
    }
    if(remote==='missing'){
     await page.evaluate(()=>document.querySelector('[data-corridor="12"]').click());
     await waitTasks('projectTasks',1);
     assert.match(await page.locator('#projectMapStatus').innerText(),/Corridor data unavailable; endpoint references only/);
     assert.doesNotMatch(await page.locator('#projectMapStatus').innerText(),/km existing railway reference/);
     await noFull();
    }
   }
   if(remote!=='none')assert.equal(started,true,'expected actual remote tile request');
   assert.deepEqual(pageErrors,[]);
  }finally{release();await page.close()}
 }
 await failedSelection({remote:'missing',expected:/Individual segment only; section data unavailable/});
 await failedSelection({localRows:[main[0],main[2]],expected:/section unresolved \(dead-end\)/});
 const area={...stations[0],id:'osm-way-999',osm_type:'way'};
 const near=way(99,[[901,22.6999,75.85],[902,22.69,75.85]]);
 await failedSelection({localRows:[...main,near],ss:[area,stations[1]],expected:/section unresolved \(attachment-ambiguous\)/});
 await failedSelection({remote:'pending',action:'clear'});
 await failedSelection({remote:'pending',action:'reset'});
 const isolated=way(98,[[911,22.72,75.85],[912,22.72,75.86]]);
 await failedSelection({localRows:[...main,isolated],remote:'pending',action:'new-click',expected:/section unresolved \(dead-end\)/});
 await failedSelection({remote:'pending',action:'project-cancel'});
 console.log('PASS actual v2 UI missing tile, dead end, ambiguous station, pending clear/reset/new click, project failure/cancellation (synthetic fixture)');


 // Actual provisional choice UI, synthetic data; touch emulation is not Safari.
 for(const mobile of [false,true]){
  const page=await browser.newPage(mobile?{viewport:{width:390,height:844},isMobile:true,hasTouch:true}:{viewport:{width:1280,height:900}});
  await fixtureNetwork(page);
  const pageErrors=[];page.on('pageerror',e=>pageErrors.push(e.message));
  const rail=way(501,[[5011,22.70,75.85],[5012,22.70,75.86]],{name:'Fixture main'});
  const parallel=way(502,[[5021,22.7001,75.85],[5022,22.7001,75.86]],{name:'Fixture parallel'});
  const ss=[station([6011,22.70005,75.851],'AAA'),station([6012,22.70005,75.859],'BBB')];
  const rr=[rail,parallel],fixture=selectionFixture(rr,ss);
  try{
   await page.route('**/data/**',r=>{
    const f=new URL(r.request().url()).pathname.split('/').pop();
    const data=f==='manifest.json'?fixture.manifest:(fixture.resources[f]??null);
    return data===null?r.abort():r.fulfill({contentType:'application/json',body:JSON.stringify(data)});
   });
   await page.goto(process.env.ATLAS_URL,{waitUntil:'domcontentloaded'});
   await page.waitForFunction(()=>document.querySelector('#mapstatus').textContent.includes('All India'));
   if(mobile)await page.locator('#toggle').tap();
   await page.locator('#routeFrom').fill('AAA');await page.locator('#routeTo').fill('BBB');
   await page.locator('#routeForm button.primary').click();
   const selects=page.locator('#routeChoices select'),confirm=page.getByRole('button',{name:'Trace selected tracks'});
   await confirm.waitFor();assert.equal(await selects.count(),2);
   assert.equal(await selects.nth(0).inputValue(),'');assert.equal(await selects.nth(1).inputValue(),'');assert.equal(await confirm.isDisabled(),true);
   assert.equal(await page.evaluate(()=>routeLayer.getLayers().length),0);
   const choose=async(i,id)=>{const value=await selects.nth(i).locator('option').filter({hasText:id}).getAttribute('value');await selects.nth(i).selectOption(value)};
   await choose(0,'501:0:0');assert.equal(await confirm.isDisabled(),true);
   if(mobile){
    await page.getByRole('button',{name:'Inspect selected track on map'}).nth(0).tap();
    assert.equal(await page.locator('#panel').isVisible(),false);
    assert.equal(await page.evaluate(()=>anchorPreview.getLayers().length),2);
    await page.locator('#toggle').tap();assert.equal(await page.locator('#panel').isVisible(),true);
    assert.notEqual(await selects.nth(0).inputValue(),'');
    assert.equal(await page.evaluate(()=>document.activeElement===document.querySelector('#routeChoices select')),true);
    // Invalidate the pending track choice through an actual map-side control.
    await page.getByRole('button',{name:'Inspect selected track on map'}).nth(0).tap();
    await page.locator('#tapMode').selectOption('segment');
    assert.equal(await selects.count(),0);
    await page.locator('#toggle').tap();
    assert.equal(await page.locator('#panel').isVisible(),true);
    assert.equal(await page.locator('#toggle').getAttribute('aria-expanded'),'true');
    assert.equal(await page.evaluate(()=>document.activeElement===document.querySelector('#toggle')),true);
    await page.locator('#tapMode').selectOption('section');
    await page.locator('#routeForm button.primary').click();
    await confirm.waitFor();
    assert.equal(await selects.count(),2);
    assert.equal(await selects.nth(0).inputValue(),'');
    assert.equal(await confirm.isDisabled(),true);
    await choose(0,'501:0:0');
   }
   await choose(1,'502:0:0');assert.equal(await confirm.isEnabled(),true);
   await confirm.click();
   await page.waitForFunction(()=>document.querySelector('#routeStatus').textContent.includes('No connected mapped node-ID path'));
   await confirm.waitFor();assert.equal(await confirm.isDisabled(),true);assert.equal(await page.evaluate(()=>routeLayer.getLayers().length),0);
   await choose(0,'501:0:0');await choose(1,'501:0:0');await confirm.click();
   await page.waitForFunction(()=>document.querySelector('#routeStatus').textContent.includes('km mapped path'));
   assert.match(await page.locator('#routeStatus').textContent(),/provisional/i);
   await page.locator('.leaflet-popup-content').filter({hasText:'Connected node-ID mapped railway'}).waitFor();
   if(mobile)await page.locator('#toggle').tap();
   await page.locator('#routeTo').fill('BB');
   assert.equal(await page.evaluate(()=>routeLayer.getLayers().length),0);
   assert.equal(await page.locator('.leaflet-popup-content').filter({hasText:'Connected node-ID mapped railway'}).count(),0);
   assert.equal(await selects.count(),0);
   assert.match(await page.locator('#routeStatus').textContent(),/Enter two exact station/);
   assert.deepEqual(pageErrors,[]);
  }finally{await page.close()}
 }
 console.log('PASS actual provisional track choice UI: no default, two endpoints, disconnected retry, selected route, stale popup and simulated-touch inspect/return');

  assert.deepEqual(errors,[]);
  console.log('PASS actual v2 UI route, clicked-edge section, individual segment, existing corridor reference, node/gauge/lifecycle/network/ambiguity, endpoint completeness and bounded corridor loading fixtures (synthetic data, not production)');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
