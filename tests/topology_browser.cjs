const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const pt=(id,lat,lon,vertexIndex)=>({nodeId:String(id),lat,lon,vertexIndex});
const way=(id,points,tags={},run=0)=>({id,run,type:'way',tags:{railway:'rail',gauge:'1676',...tags},geometry:points.map((p,i)=>pt(...p,run+i))});
const a=[101,22.70,75.85],b=[102,22.70,75.86],c=[103,22.71,75.86],d=[104,22.71,75.88];
const station=(p,ref)=>({id:p[0],osm_type:'node',lat:p[1],lon:p[2],tags:{railway:'station',network:'IR',name:ref,'railway:ref':ref}});
(async()=>{
 const browser=await chromium.launch({headless:true});
 const p=await browser.newPage({viewport:{width:1280,height:900}});
 const errors=[];p.on('pageerror',e=>errors.push(e.message));
 const stations=[station(a,'AAA'),station(d,'DDD')];
 const main=[way(10,[a,b]),way(11,[b,c],{service:'crossover'}),way(12,[c,d])];
 let rows=main;
 try{
  await p.route('**/data/**',r=>{
   const file=new URL(r.request().url()).pathname.split('/').pop();
   const data=file==='manifest.json'?{topologySchemaVersion:2,fixture:true,prototype:true,generated:'2026-01-01',stations:2,cells:['22_75']}:file==='stations.json'?stations:file==='overview.json'?main.map(w=>({...w,geometry:w.geometry.map(q=>[q.lat,q.lon])})):file==='22_75.json'?rows:null;
   return data===null?r.abort():r.fulfill({contentType:'application/json',body:JSON.stringify(data)});
  });
  await p.goto(process.env.ATLAS_URL,{waitUntil:'domcontentloaded'});
  await p.waitForFunction(()=>document.querySelector('#mapstatus').textContent.includes('All India'));
  assert.match(await p.locator('#freshness').innerText(),/SYNTHETIC FIXTURE/);
  await p.locator('#routeFrom').fill('AAA');await p.locator('#routeTo').fill('DDD');await p.locator('#routeForm button.primary').click();
  await p.waitForFunction(()=>document.querySelector('#routeStatus').textContent.includes('km mapped path'));
  const path=await p.evaluate(()=>routeLayer.getLayers()[0].getLatLngs().map(q=>[q.lat,q.lng]));
  assert.deepEqual(path,[a,b,c,d].map(q=>q.slice(1)));
  assert.match(await p.locator('#routeStatus').innerText(),/shared station node/);
  await p.locator('#atlasclear').click();assert.equal(await p.evaluate(()=>routeLayer.getLayers().length),0);
  const result=await p.evaluate(({main,a,b,c,d,stations})=>{
   const route=(ways,ss=stations)=>AtlasTopology.route(ways,ss[0],ss[1]);
   const make=(id,points,tags={},run=0)=>({id,run,tags:{railway:'rail',gauge:'1676',...tags},geometry:points.map((q,i)=>({nodeId:String(q[0]),lat:q[1],lon:q[2],vertexIndex:run+i}))});
   const disconnected=[main[0],make(11,[[999,b[1],b[2]],c]),main[2]];
   const badGauge=[main[0],make(11,[b,c],{gauge:''}),make(12,[c,d],{gauge:'1000'})];
   const ambiguous={id:'osm-way-9',osm_type:'way',lat:a[1],lon:a[2],tags:{railway:'station'}};
   let mixed=false,conflict=false;
   try{route([main[0],{...main[1],geometry:[...main[1].geometry.slice(0,1),null]}])}catch{mixed=true}
   try{route([main[0],make(10,[a,c]),...main.slice(1)])}catch{conflict=true}
   return {disconnected:route(disconnected).status,badGauge:route(badGauge).status,siding:route([main[0],make(11,[b,c],{service:'siding'}),main[2]]).status,lifecycle:route([main[0],make(11,[b,c],{'disused:railway':'rail'}),main[2]]).status,duplicate:route([...main,main[0]]).points,ambiguous:route([...main,make(99,[[901,a[1],a[2]],[902,a[1]-.01,a[2]]])],[ambiguous,stations[1]]).status,split:route([make(10,[a,b]),make(10,[c,d],{},3)]).status,mixed,conflict};
  },{main,a,b,c,d,stations});
  assert.deepEqual(result.duplicate,path);for(const k of ['disconnected','badGauge','siding','lifecycle','split'])assert.equal(result[k],'no-path',k);
  assert.equal(result.ambiguous,'attachment-ambiguous');assert.ok(result.mixed&&result.conflict);
  const expanded=await p.evaluate(async({main,stations})=>{
   const keys=['22_75',...Array.from({length:8},(_,i)=>'22_'+(76+i))];let calls=[];
   const r=await AtlasTopology.loadRoute({cells:keys},...stations,async k=>{calls.push(k);return k==='22_75'?[main[0]]:k==='22_83'?main.slice(1):[]});
   const bounded=await AtlasTopology.loadRoute({cells:Array.from({length:60},(_,i)=>'22_'+i)},...stations,async()=>[],{limit:48});
   return {status:r.status,calls,points:r.points,bounded:bounded.status,count:bounded.loaded};
  },{main,stations});
  assert.equal(expanded.status,'ok');assert.deepEqual(expanded.points,path);assert.equal(expanded.calls.length,9);assert.equal(expanded.bounded,'incomplete');assert.equal(expanded.count,48);
  await p.evaluate(()=>map.setView([22.7,75.855],13));
  await p.waitForFunction(()=>document.querySelector('#mapstatus').textContent.includes('hosted OSM data'));
  // Route cleared: actual UI tap mode must not claim a full v2 section.
  await p.locator('#tapMode').selectOption('section');
  const tap=await p.evaluate(()=>{const q=map.latLngToContainerPoint([22.7,75.855]),rect=map.getContainer().getBoundingClientRect();return {x:q.x+rect.left,y:q.y+rect.top}});
  await p.mouse.click(tap.x,tap.y);
  await p.locator('.leaflet-popup-content').filter({hasText:'Mapped railway segment'}).waitFor();
  assert.match(await p.locator('#routeStatus').innerText(),/Individual segment only/);assert.equal(await p.evaluate(()=>routeLayer.getLayers().length),0);
  assert.deepEqual(errors,[]);
  console.log('PASS actual v2 UI route geometry, segment-only fallback, node/gauge/lifecycle/ambiguity and bounded loading fixtures (synthetic data, not production)');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
