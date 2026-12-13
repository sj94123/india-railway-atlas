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
 const stations=[station(a,'G'),station(d,'JBP')];
 const main=[way(10,[a,b]),way(11,[b,c],{service:'crossover'}),way(12,[c,d])];
 const lifecycleRows=[way(31,[[301,22.705,75.85],[302,22.705,75.86]],{disused:'yes',tracks:'2'}),way(32,[[303,22.706,75.85],[304,22.706,75.86]],{construction:'rail',tracks:'3'}),way(33,[[305,22.707,75.85],[306,22.707,75.86]],{proposed:'rail',tracks:'2'})];
 let rows=[...main,...lifecycleRows];
 try{
  await p.route('**/data/**',r=>{
   const file=new URL(r.request().url()).pathname.split('/').pop();
   const data=file==='manifest.json'?{topologySchemaVersion:2,fixture:true,prototype:true,generated:'2026-01-01',stations:2,cells:['22_75']}:file==='stations.json'?stations:file==='overview.json'?[...main,...lifecycleRows].map(w=>({...w,geometry:w.geometry.map(q=>[q.lat,q.lon])})):file==='22_75.json'?rows:null;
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
  assert.match(await p.locator('#routeStatus').innerText(),/shared station node/);
  assert.match(await p.locator('#routeStatus').innerText(),/network tags unverified on part of path/);
  await p.locator('#atlasclear').click();assert.equal(await p.evaluate(()=>routeLayer.getLayers().length),0);
  const result=await p.evaluate(({main,a,b,c,d,stations})=>{
   const route=(ways,ss=stations)=>AtlasTopology.route(ways,ss[0],ss[1]);
   const make=(id,points,tags={},run=0)=>({id,run,tags:{railway:'rail',gauge:'1676',...tags},geometry:points.map((q,i)=>({nodeId:String(q[0]),lat:q[1],lon:q[2],vertexIndex:run+i}))});
   const disconnected=[main[0],make(11,[[999,b[1],b[2]],c]),main[2]];
   const badGauge=[main[0],make(11,[b,c],{gauge:''}),make(12,[c,d],{gauge:'1000'})];
   const networkCases={};for(const tags of [{network:'Delhi Metro'},{operator:'Pakistan Railways'},{network:'IR',operator:'DFCCIL'},{network:'IR',operator:'Mumbai Suburban'}])networkCases[JSON.stringify(tags)]=route([main[0],make(11,[b,c],tags),main[2]]).status;
   const unknownNetwork=route(main).unknownNetwork;
   const ambiguous={id:'osm-way-9',osm_type:'way',lat:a[1],lon:a[2],tags:{railway:'station'}};
   let mixed=false,conflict=false;
   try{route([main[0],{...main[1],geometry:[...main[1].geometry.slice(0,1),null]}])}catch{mixed=true}
   try{route([main[0],make(10,[a,c]),...main.slice(1)])}catch{conflict=true}
   return {disconnected:route(disconnected).status,badGauge:route(badGauge).status,siding:route([main[0],make(11,[b,c],{service:'siding'}),main[2]]).status,lifecycle:route([main[0],make(11,[b,c],{'disused:railway':'rail'}),main[2]]).status,duplicate:route([...main,main[0]]).points,ambiguous:route([...main,make(99,[[901,a[1],a[2]],[902,a[1]-.01,a[2]]])],[ambiguous,stations[1]]).status,split:route([make(10,[a,b]),make(10,[c,d],{},3)]).status,mixed,conflict,networkCases,unknownNetwork};
  },{main,a,b,c,d,stations});
  assert.deepEqual(result.duplicate,path);for(const k of ['disconnected','badGauge','siding','lifecycle','split'])assert.equal(result[k],'no-path',k);
  assert.equal(result.ambiguous,'attachment-ambiguous');assert.ok(result.mixed&&result.conflict);
  assert.deepEqual(Object.values(result.networkCases),['no-path','no-path','no-path','ok']);assert.equal(result.unknownNetwork,true);
  const lifecycle=await p.evaluate(({main,a,b,c,d,stations})=>{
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
    return {expected,state:AtlasTopology.lifecycle(middle.tags),route:AtlasTopology.route(ways,...stations).status};
   });
   const active={...main[0],tags:{railway:'rail',gauge:'1676'}};
   const adjacent=(id,tags)=>({...active,id,tags:{...active.tags,...tags},geometry:active.geometry.map(q=>({...q,lat:q.lat+.0001}))});
   const inactive=adjacent(90,{'proposed:railway':'rail'}),abandoned=adjacent(91,{abandoned:'yes'}),building=adjacent(92,{construction:'rail'});
   const evidence=parallelEvidence([active,inactive,abandoned,building]);
   return {results,operational:evidence.get(featureKey(active)).operational,construction:evidence.get(featureKey(active)).construction,excluded:!evidence.has(featureKey(inactive))&&!evidence.has(featureKey(abandoned)),warning:gradeWarning({detail:'grade-incidence-incomplete'}),conflict:gradeWarning({gradeConflicts:{nodes:['1']}})};
  },{main,a,b,c,d,stations});
  for(const x of lifecycle.results){assert.equal(x.state,x.expected);assert.equal(x.route,x.expected==='operational'?'ok':'no-path',JSON.stringify(x));}
  assert.equal(lifecycle.operational,1);assert.equal(lifecycle.construction,1);assert.ok(lifecycle.excluded);
  assert.match(lifecycle.warning,/Grade incidence evidence incomplete/);assert.match(lifecycle.conflict,/Conflicting bridge\/tunnel/);
  // Six complete real OSM way runs from #51 artifact 16661993277, Dec 11 2026
  // Geofabrik India. OSM contributors, ODbL (https://www.openstreetmap.org/copyright).
  // ZIP SHA256 d5b535ab407cf4bba4a3a019de55c0573525b5ae7a549b33933fd25aafd09455.
  // Binding SHA256 64da1bd9c394c1ac14f938ef4d91860a926fff35d314578d8a313cfd650bf61b.
  // All run=0; vertex indices restored from order. Synthetic test anchors
  // on real vertices are not actual station records.
  const gradeExcerpt=[[82624610,{"name":"Mumbai - Delhi Railway","railway":"rail","gauge":"1676","electrified":"contact_line","voltage":"25000","frequency":"50","maxspeed":"130","usage":"main","tunnel":"yes","layer":"-1"},[["1149274188",20.410807,72.913499],["1519091071",20.401256,72.912244],["6960351422",20.383298,72.90993],["11815136854",20.379315,72.909417],["11815158180",20.377898,72.909231],["11815158183",20.37763,72.909194],["12137904333",20.372724,72.908571],["6960351426",20.369154,72.908118],["5566618658",20.367043,72.907853],["11815136867",20.366911,72.907839],["11815136860",20.363759,72.907427]]],[99363006,{"name":"Mumbai - Delhi Railway","railway":"rail","gauge":"1676","electrified":"contact_line","voltage":"25000","frequency":"50","maxspeed":"130","usage":"main","bridge":"yes","layer":"1"},[["1149274314",20.410973,72.913521],["1149274188",20.410807,72.913499]]],[277886224,{"railway":"rail","gauge":"1676","electrified":"contact_line","voltage":"25000","frequency":"50","usage":"main","tunnel":"yes","layer":"-1"},[["2823303649",28.653735,77.32002],["2823303643",28.653219,77.319378]]],[662315643,{"railway":"rail","gauge":"1676","electrified":"contact_line","voltage":"25000","frequency":"50","usage":"main","bridge":"yes","layer":"1"},[["6200574413",28.652934,77.319052],["2823303642",28.653041,77.31916],["7476804617",28.653132,77.319266],["2823303643",28.653219,77.319378]]],[1326221652,{"name":"Bhairabi Sairang Railway Link","railway":"rail","gauge":"1676","electrified":"construction","usage":"main","tunnel":"yes","layer":"-1"},[["3011847830",24.187469,92.539707],["12270681433",24.18833,92.539847],["12270681432",24.188756,92.539931],["12270681434",24.189165,92.540035]]],[1326221653,{"name":"Bhairabi Sairang Railway Link","railway":"rail","gauge":"1676","electrified":"construction","usage":"main","bridge":"yes","layer":"1"},[["12270681434",24.189165,92.540035],["12442401963",24.189357,92.540079]]]];
  const gradeCases=await p.evaluate(args=>(({gradeExcerpt,main,a,b,c,d,stations},AtlasTopology)=>{
 const make=(id,points,tags={},run=0)=>({id,run,tags:{railway:'rail',gauge:'1676',...tags},geometry:points.map((q,i)=>({nodeId:String(q[0]),lat:q[1],lon:q[2],vertexIndex:run+i}))});
 const anchor=p=>({id:p.nodeId,osm_type:'node',lat:p.lat,lon:p.lon,tags:{network:'IR',gauge:'1676'}});
 const real=[];
 for(let i=0;i<gradeExcerpt.length;i+=2){
  const [x,y]=gradeExcerpt.slice(i,i+2).map(([id,tags,pts])=>make(id,pts,tags));
  const xa=[x.geometry[0],x.geometry.at(-1)].find(p=>!y.geometry.some(q=>q.nodeId===p.nodeId));
  const ya=[y.geometry[0],y.geometry.at(-1)].find(p=>!x.geometry.some(q=>q.nodeId===p.nodeId));
  const r=AtlasTopology.route([x,y],anchor(xa),anchor(ya));
  real.push({status:r.status,ways:[...new Set((r.ways||[]).map(w=>w.id))],conflicts:r.gradeConflicts,km:r.km});
 }
 const bridge=make(201,[a,b],{bridge:'yes',layer:'1'}),tunnel=make(202,[b,c],{tunnel:'yes',layer:'-1'});
 const crossing=make(203,[[901,22.69,75.86],b,c],{tunnel:'yes',layer:'-1'});
 const extra=make(204,[b,[903,22.69,75.86]]);
 const contradictory=make(205,[b,c],{bridge:'yes',tunnel:'yes'});
 const unrelated=make(206,[[910,23.1,76.2],[911,23.1,76.21]],{bridge:'yes',tunnel:'yes'});
 const positive=AtlasTopology.route([bridge,tunnel,main[2]],...stations);
 const interior=AtlasTopology.route([bridge,crossing,main[2]],...stations);
 const multi=AtlasTopology.route([bridge,tunnel,extra,main[2]],...stations);
 const bad=AtlasTopology.route([bridge,contradictory,main[2]],...stations);
 const clean=AtlasTopology.route([...main,unrelated],...stations);
 const section=AtlasTopology.section([bridge,tunnel,main[2]],stations,bridge,{lat:22.7,lon:75.855});
 return {real,positive,interior,multi,bad,clean,section};
})(args,AtlasTopology),{gradeExcerpt,main,a,b,c,d,stations});
  for(const [i,r] of gradeCases.real.entries()){
   assert.equal(r.status,'ok');
   assert.deepEqual(r.ways.sort((a,b)=>a-b),gradeExcerpt.slice(i*2,i*2+2).map(x=>x[0]).sort((a,b)=>a-b));
   assert.deepEqual(r.conflicts,{nodes:[],ways:[],edges:[]});
  }
  assert.equal(gradeCases.positive.status,'ok');
  for(const k of ['interior','multi','bad'])assert.notEqual(gradeCases[k].status,'ok',k);
  for(const k of ['interior','multi'])assert.ok(gradeCases[k].gradeConflicts.nodes.includes(String(b[0])));
  assert.ok(gradeCases.bad.gradeConflicts.ways.includes('205:0'));
  assert.equal(gradeCases.clean.status,'ok');assert.ok(gradeCases.clean.gradeConflicts.edges.includes('206:0:0'));
  assert.equal(gradeCases.section.status,'ok');assert.equal(gradeCases.section.edgeId,'201:0:0');
  console.log('PASS grade transitions (six provenance-bound real runs; synthetic anchors), conflict isolation and clicked-edge section');
  // Lead #7671417630: complete runs can arrive before all incidences at a far node.
  const incidence=await p.evaluate(async()=>{
 const make=(id,pts,tags={})=>({id,run:0,tags:{railway:'rail',gauge:'1676',network:'IR',...tags},geometry:pts.map((p,i)=>({nodeId:String(p[0]),lat:p[1],lon:p[2],vertexIndex:i}))});
 const station=p=>({id:String(p[0]),osm_type:'node',lat:p[1],lon:p[2],tags:{network:'IR',gauge:'1676'}});
 const a=[1,20.1,70.1],b=[2,24.1,75.1],c=[3,20.1,80.1],d=[4,24.2,75.2];
 const bridge=make(1,[a,b],{bridge:'yes',layer:'1'}),tunnel=make(2,[b,c],{tunnel:'yes',layer:'-1'}),extra=make(3,[b,d]);
 const index=rows=>{const tiles={};for(const w of rows){
  const ys=w.geometry.map(p=>p.lat),xs=w.geometry.map(p=>p.lon);
  for(let y=Math.floor(Math.min(...ys));y<=Math.floor(Math.max(...ys));y++)for(let x=Math.floor(Math.min(...xs));x<=Math.floor(Math.max(...xs));x++)(tiles[y+'_'+x]??=[]).push(w);
 }return tiles;};
 const run=async(rows,options={},drop=[])=>{const tiles=index(rows),calls=[];let active=true;
  const result=await AtlasTopology.loadRoute({cells:Object.keys(tiles).filter(k=>!drop.includes(k))},station(a),station(c),async k=>{calls.push(k);if(options.cancel&&k==='24_75')active=false;return tiles[k];},{limit:options.limit??48,active:()=>active});
  return {result,calls};
 };
 const negative=await run([bridge,tunnel,extra]),positive=await run([bridge,tunnel]),bounded=await run([bridge,tunnel],{limit:8}),missing=await run([bridge,tunnel],{},['24_75']),cancelled=await run([bridge,tunnel],{cancel:true});
 const ungraded=make(2,[b,c]),hiddenTunnel=make(3,[b,d],{tunnel:'yes',layer:'-1'});
 const unseen=await run([bridge,ungraded,hiddenTunnel]),plain=await run([make(1,[a,b]),ungraded]),plainCap=await run([make(1,[a,b]),ungraded],{limit:8});
 const x=[11,22.99,75.99],y=[12,23,76],z=[13,23.01,75.99],q=[14,23.02,76.01];
 const l=make(11,[x,y],{bridge:'yes',layer:'1'}),r=make(12,[y,z],{tunnel:'yes',layer:'-1'}),e=make(13,[y,q]);
 const point={lat:22.995,lon:75.995},tiles=index([l,r]),badTiles=index([l,r,e]);
 const section=await AtlasTopology.loadSection({cells:Object.keys(tiles)},[station(x),station(z)],l,point,async k=>tiles[k]);
 const badSection=await AtlasTopology.loadSection({cells:Object.keys(badTiles)},[station(x),station(z)],l,point,async k=>badTiles[k]);
 const missingSection=await AtlasTopology.loadSection({cells:Object.keys(tiles).filter(k=>k!=='23_76')},[station(x),station(z)],l,point,async k=>tiles[k]);
 // A projected approach uses only a short portion of a long edge, but
 // conflict at its distant endpoint still invalidates the whole edge.
 const start=[21,20.1,70.1],join=[22,20.1,70.11],far=[23,24.1,75.1];
 const click=make(21,[start,join]),long=make(22,[join,far],{bridge:'yes',layer:'1'});
 const third=make(23,[far,[24,24.2,75.2]],{tunnel:'yes',layer:'-1'}),fourth=make(24,[far,[25,24.2,75.0]]);
 const projected={id:'osm-way-999',osm_type:'way',lat:20.108,lon:70.11998,tags:{network:'IR',gauge:'1676'}};
 const sectionPoint={lat:20.1,lon:70.105};
 const runSection=async(rows,options={})=>{const ts=index(rows),calls=[];let active=true;
  const result=await AtlasTopology.loadSection({cells:Object.keys(ts)},[station(start),projected],click,sectionPoint,async k=>{calls.push(k);if(options.cancel&&k==='24_75')active=false;return ts[k];},{limit:options.limit??48,active:()=>active});
  return {result,calls};
 };
 const projectedGood=await runSection([click,long]),projectedBad=await runSection([click,long,third,fourth]),projectedCap=await runSection([click,long],{limit:1}),projectedCancel=await runSection([click,long],{cancel:true});
 return {negative,positive,bounded,missing,cancelled,section,badSection,missingSection,unseen,plain,plainCap,projectedGood,projectedBad,projectedCap,projectedCancel};
});
  assert.notEqual(incidence.negative.result.status,'ok');
  assert.ok(incidence.negative.calls.includes('24_75'));
  assert.ok(incidence.negative.result.gradeConflicts.nodes.includes('2'));
  assert.equal(incidence.positive.result.status,'ok');
  assert.equal(incidence.positive.calls[8],'24_75');
  assert.equal(incidence.positive.calls.length,9);
  assert.equal(incidence.bounded.result.status,'incomplete');
  assert.equal(incidence.bounded.result.detail,'grade-incidence-incomplete');
  assert.equal(incidence.bounded.calls.length,8);
  assert.equal(incidence.missing.result.status,'incomplete');
  assert.equal(incidence.missing.result.detail,'grade-incidence-incomplete');
  assert.equal(incidence.cancelled.result.status,'cancelled');
  assert.equal(incidence.section.status,'ok');
  assert.equal(incidence.section.edgeId,'11:0:0');
  assert.notEqual(incidence.badSection.status,'ok');
  assert.ok(incidence.badSection.gradeConflicts.nodes.includes('12'));
  assert.equal(incidence.missingSection.status,'incomplete');
  assert.equal(incidence.missingSection.detail,'grade-incidence-incomplete');
  assert.notEqual(incidence.unseen.result.status,'ok');
  assert.ok(incidence.unseen.calls.includes('24_75'));
  assert.ok(incidence.unseen.result.gradeConflicts.nodes.includes('2'));
  assert.equal(incidence.plain.result.status,'ok');
  assert.ok(incidence.plain.calls.includes('24_75'));
  assert.equal(incidence.plainCap.result.status,'incomplete');
  assert.equal(incidence.plainCap.result.detail,'grade-incidence-incomplete');
  assert.equal(incidence.projectedGood.result.status,'ok');
  assert.equal(incidence.projectedGood.result.edgeId,'21:0:0');
  assert.ok(incidence.projectedGood.calls.includes('24_75'));
  assert.notEqual(incidence.projectedBad.result.status,'ok');
  assert.ok(incidence.projectedBad.result.gradeConflicts.nodes.includes('23'));
  assert.equal(incidence.projectedCap.result.status,'incomplete');
  assert.equal(incidence.projectedCap.result.detail,'grade-incidence-incomplete');
  assert.equal(incidence.projectedCancel.result.status,'cancelled');
  console.log('PASS bounded path incidence: delayed and unseen conflicts, valid paths, cap, missing cell, cancellation, section boundary and projected approach');
  const group=await p.evaluate(()=>{
 const make=(id,pts,tags={})=>({id,run:0,tags:{railway:'rail',gauge:'1676',network:'IR',...tags},geometry:pts.map((p,i)=>({nodeId:String(p[0]),lat:p[1],lon:p[2],vertexIndex:i}))});
 const st=(p,id=p[0])=>({id:String(id),osm_type:typeof id==='number'?'node':'way',lat:p[1],lon:p[2],tags:{network:'IR',gauge:'1676'}});
 const a=[1,22.7,75.850],b=[2,22.7,75.852],c=[3,22.70012,75.850],d=[4,22.70012,75.852],z=[5,22.70012,75.862],west=[6,22.7,75.84];
 const A=st([0,22.70006,75.851],'area'),Z=st(z),W=st(west);
 const one=make(1,[a,b]),two=make(2,[c,d]),cross=make(3,[b,d],{service:'crossover'}),east=make(4,[d,z]),w=make(5,[west,a]);
 const rows=[one,two,cross,east,w],route=(xs,from=A,to=Z)=>AtlasTopology.route(xs,from,to);
 return {positive:route(rows),reverse:route(rows,Z,A),opposing:route(rows,A,W),disconnected:route([one,two,east,w]),junction:route([one,two,make(3,[b,d]),east,w]),badGauge:route([one,two,make(3,[b,d],{service:'crossover',gauge:'1000'}),east,w]),unknown:route([one,two,make(3,[b,d],{service:'crossover',gauge:''}),east,w]),stacked:route([one,make(2,[c,d],{bridge:'yes',layer:'1'}),cross,east,w]),distant:route([one,two,make(3,[b,[9,22.71,75.852],d],{service:'crossover'}),east,w]),direct:route(rows,st(a),Z),section:AtlasTopology.section(rows,[A,Z],east,{lat:22.70012,lon:75.857}),rejected:AtlasTopology.section([one,two,east,w],[A,Z],east,{lat:22.70012,lon:75.857})};
});
  for(const k of ['positive','reverse','opposing','direct','section'])assert.equal(group[k].status,'ok',k);
  for(const k of ['disconnected','junction','badGauge','unknown','stacked','distant'])assert.equal(group[k].status,'attachment-ambiguous',k);
  assert.notEqual(group.rejected.status,'ok');
  assert.equal(group.positive.attachments[0].mode,'provisional local station track group');
  assert.equal(group.reverse.attachments[1].mode,'provisional local station track group');
  assert.equal(group.direct.attachments[0].mode,'shared station node');
  assert.equal(group.section.edgeId,'4:0:0');
  assert.ok(group.positive.points.every(p=>Math.abs(p[0]-22.70012)<1e-10));
  assert.ok(group.opposing.points.every(p=>Math.abs(p[0]-22.7)<1e-10));
  assert.ok(group.positive.incidenceNodes.some(p=>p.nodeId==='2'));
  assert.ok(Math.abs(group.positive.km-group.reverse.km)<1e-9);
  console.log('PASS bounded local station track group, opposing directed anchors, rejection and clicked section');
  const earlyAmbiguity=await p.evaluate(async()=>{
 const make=(id,points,tags={})=>({id,run:0,tags:{railway:'rail',gauge:'1676',network:'IR',...tags},geometry:points.map((q,i)=>({nodeId:String(q[0]),lat:q[1],lon:q[2],vertexIndex:i}))});
 const A={id:'osm-way-901',osm_type:'way',lat:22.70005,lon:75.8502,tags:{network:'IR'}};
 const B={id:4,osm_type:'node',lat:22.7001,lon:75.86,tags:{network:'IR'}};
 const short=make(101,[[3,22.7001,75.85],[4,22.7001,75.86]]);
 const near=make(102,[[1,22.7,75.85],[2,22.7,75.86]]);
 const long=make(103,[[1,22.7,75.85],[5,22.7,90.1]],{bridge:'yes'});
 const hidden=make(104,[[6,22.71,90.1],[5,22.7,90.1],[7,22.69,90.1]],{tunnel:'yes'});
 const cells=Array.from({length:55},(_,i)=>'22_'+(75+i));
 const run=async(w,extra=[],limit=48,drop=[],cancel=false)=>{
  const calls=[];let bytes=0,active=true;
  const result=await AtlasTopology.loadRoute({cells:cells.filter(k=>!drop.includes(k))},A,B,async k=>{
   calls.push(k);
   const x=Number(k.split('_')[1]);
   const rows=[...(x===75?[short]:[]),...(x>=75&&x<=(w===long?90:75)?[w]:[]),...(x===90?extra:[])];
   bytes+=JSON.stringify(rows).length;
   if(cancel&&x===90)active=false;
   return rows;
  },{limit,active:()=>active});
  return {status:result.status,detail:result.detail,calls,bytes,points:result.points};
 };
 return {stable:await run(near),far:await run(long),restored:await run(long,[hidden]),cap:await run(long,[],8),missing:await run(long,[],48,['22_90']),cancel:await run(long,[],48,[],true)};
});
  assert.equal(earlyAmbiguity.stable.status,'attachment-ambiguous');
  assert.equal(earlyAmbiguity.stable.calls.length,8);
  assert.ok(earlyAmbiguity.stable.bytes<2000);
  assert.equal(earlyAmbiguity.far.status,'attachment-ambiguous');
  assert.equal(earlyAmbiguity.far.calls[8],'22_90');
  assert.equal(earlyAmbiguity.far.calls.length,9);
  assert.equal(earlyAmbiguity.restored.status,'ok');
  assert.equal(earlyAmbiguity.restored.calls[8],'22_90');
  assert.ok(earlyAmbiguity.restored.points.every(p=>Math.abs(p[0]-22.7001)<1e-9));
  assert.equal(earlyAmbiguity.cap.detail,'grade-incidence-incomplete');
  assert.equal(earlyAmbiguity.cap.calls.length,8);
  assert.equal(earlyAmbiguity.missing.detail,'grade-incidence-incomplete');
  assert.equal(earlyAmbiguity.cancel.status,'cancelled');
  console.log('PASS deterministic endpoint ambiguity stops bounded loading only after raw grade incidence is complete');
  const expanded=await p.evaluate(async({main,stations})=>{
   const keys=['22_75',...Array.from({length:8},(_,i)=>'22_'+(76+i))];let calls=[];
   const r=await AtlasTopology.loadRoute({cells:keys},...stations,async k=>{calls.push(k);return k==='22_75'?[main[0]]:k==='22_83'?main.slice(1):[]});
   const bounded=await AtlasTopology.loadRoute({cells:Array.from({length:60},(_,i)=>'22_'+i)},...stations,async()=>[],{limit:48});
   return {status:r.status,calls,points:r.points,bounded:bounded.status,count:bounded.loaded};
  },{main,stations});
  assert.equal(expanded.status,'ok');assert.deepEqual(expanded.points,path);assert.equal(expanded.calls.length,9);assert.equal(expanded.bounded,'incomplete');assert.equal(expanded.count,48);
  const ordering=await p.evaluate(async()=>{
   const A={id:501,osm_type:'node',lat:20.5,lon:70.5,tags:{network:'IR'}},B={id:502,osm_type:'node',lat:29.5,lon:79.5,tags:{network:'IR'}};
   const cells=Array.from({length:100},(_,i)=>(20+Math.floor(i/10))+'_'+(70+i%10));
   const called=[];const bounded=await AtlasTopology.loadRoute({cells},A,B,async k=>{called.push(k);return []});
   const s={id:601,osm_type:'node',lat:22.7,lon:75.99995,tags:{network:'IR'}},z={id:604,osm_type:'node',lat:22.71,lon:75.99,tags:{network:'IR'}};
   const real=[601,22.7,76.00005],east=[602,22.71,76.00005],west=[603,22.7,75.9999],dest=[604,z.lat,z.lon];
   const make=(id,points)=>({id,run:0,tags:{railway:'rail',gauge:'1676',network:'IR'},geometry:points.map((q,i)=>({nodeId:String(q[0]),lat:q[1],lon:q[2],vertexIndex:i}))});
   const bridge=make(701,[east,dest]),alternate=make(702,[west,dest]),direct=make(703,[real,east]);
   const data={'22_75':[alternate,bridge],'22_76':[bridge,direct]};
   const m={cells:['22_75','22_76']},load=k=>Promise.resolve(data[k]);
   const result=await AtlasTopology.loadRoute(m,s,z,load);
   const reversed=await AtlasTopology.loadRoute({cells:[...m.cells].reverse()},s,z,load);
   const partial=await AtlasTopology.loadRoute(m,s,z,load,{limit:1});
   const area={...s,id:'osm-way-999',osm_type:'way'};
   const ambiguous=await AtlasTopology.loadRoute(m,area,z,load);
   return {called,bounded:bounded.status,first:result.points,reversed:reversed.points,mode:result.attachments?.[0].mode,partial:partial.status,detail:partial.detail,ambiguous:ambiguous.status,required:result.endpointTiles};
  });
  assert.equal(ordering.called.length,48);assert.ok(ordering.called.slice(0,2).includes('20_70')&&ordering.called.slice(0,2).includes('29_79'));
  assert.equal(ordering.bounded,'incomplete');assert.equal(ordering.required,2);
  assert.deepEqual(ordering.first,[[22.7,76.00005],[22.71,76.00005],[22.71,75.99]]);
  assert.deepEqual(ordering.reversed,ordering.first);assert.equal(ordering.mode,'shared station node');
  assert.equal(ordering.partial,'incomplete');assert.equal(ordering.detail,'endpoint-neighborhood-incomplete');assert.equal(ordering.ambiguous,'attachment-ambiguous');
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
  const sectionCases=await p.evaluate(({main,a,b,c,d,stations})=>{
   const point={lat:22.7,lon:75.855};
   const make=(id,pts,tags={},run=0)=>({id,run,tags:{railway:'rail',gauge:'1676',...tags},geometry:pts.map((q,i)=>({nodeId:String(q[0]),lat:q[1],lon:q[2],vertexIndex:run+i}))});
   const s=(ways,ss=stations,clicked=main[0])=>AtlasTopology.section(ways,ss,clicked,point);
   const bypass=make(91,[a,d]),otherRun=make(10,[[901,22.7,75.85],[902,22.7,75.86]],{},3);
   const ambiguous={id:'osm-way-9',osm_type:'way',lat:a[1],lon:a[2],tags:{railway:'station'}};
   return {bypass:s([...main,bypass,make(92,[b,a])]),run:s([...main,otherRun]),gauge:s([...main.slice(0,2),make(12,[c,d],{gauge:'1000'})]).status,dead:s(main.slice(0,1)).status,ambiguous:s([...main,otherRun],[ambiguous,stations[1]]).status,missing:s(main,stations,otherRun).status};
  },{main,a,b,c,d,stations});
  assert.deepEqual(sectionCases.bypass.points,path);assert.equal(sectionCases.bypass.edgeId,'10:0:0');
  assert.deepEqual(sectionCases.run.points,path);assert.equal(sectionCases.run.edgeId,'10:0:0');
  assert.notEqual(sectionCases.gauge,'ok');assert.notEqual(sectionCases.dead,'ok');assert.notEqual(sectionCases.ambiguous,'ok');assert.equal(sectionCases.missing,'clicked-edge-unavailable');
  const incomplete=await p.evaluate(async({main,stations})=>AtlasTopology.loadSection({cells:['22_75']},stations,main[0],{lat:22.7,lon:75.855},async()=>main,{limit:0}),{main,stations});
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
  const pageErrors=[];page.on('pageerror',e=>pageErrors.push(e.message));
  let release,started=false;
  const gate=new Promise(resolve=>{release=resolve});
  try{
   await page.route('**/data/**',async r=>{
    const file=new URL(r.request().url()).pathname.split('/').pop();
    if(file==='22_76.json'){
     started=true;
     if(remote==='missing')return r.fulfill({status:503,body:'fixture unavailable'});
     if(remote==='pending')await gate;
     return r.fulfill({contentType:'application/json',body:'[]'});
    }
    const value=file==='manifest.json'?{topologySchemaVersion:2,fixture:true,prototype:true,generated:'2026-01-01',stations:ss.length,cells:remote==='none'?['22_75']:['22_75','22_76']}:file==='stations.json'?ss:file==='overview.json'?localRows.map(w=>({...w,geometry:w.geometry.map(q=>[q.lat,q.lon])})):file==='22_75.json'?localRows:null;
    return value===null?r.abort():r.fulfill({contentType:'application/json',body:JSON.stringify(value)});
   });
   await page.goto(process.env.ATLAS_URL,{waitUntil:'domcontentloaded'});
   await page.waitForFunction(()=>document.querySelector('#mapstatus').textContent.includes('All India'));
   await page.evaluate(()=>map.setView([22.71,75.86],14,{animate:false}));
   await page.waitForFunction(()=>document.querySelector('#mapstatus').textContent.includes('hosted OSM data'));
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
    // Mode change is a real selection action, cancelling the prior corridor.
    await page.locator('#tapMode').selectOption('segment');
    release();await waitTasks('projectTasks',1);
    assert.match(await page.locator('#projectMapStatus').innerText(),/corridor cleared/i);
    await noFull();
   }else{
    await clickTrack();await page.waitForFunction(()=>window.sectionTasks.length===1);
    if(remote==='pending'){
     await page.waitForFunction(()=>document.querySelector('#routeStatus').textContent.includes('Tracing clicked-edge'));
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
 await failedSelection({localRows:[main[0]],expected:/section unresolved \(dead-end\)/});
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
  const pageErrors=[];page.on('pageerror',e=>pageErrors.push(e.message));
  const rail=way(501,[[5011,22.70,75.85],[5012,22.70,75.86]],{name:'Fixture main'});
  const parallel=way(502,[[5021,22.7001,75.85],[5022,22.7001,75.86]],{name:'Fixture parallel'});
  const ss=[station([6011,22.70005,75.851],'AAA'),station([6012,22.70005,75.859],'BBB')];
  const rr=[rail,parallel];
  try{
   await page.route('**/data/**',r=>{
    const f=new URL(r.request().url()).pathname.split('/').pop();
    const data=f==='manifest.json'?{topologySchemaVersion:2,fixture:true,prototype:true,generated:'2026-01-01',stations:ss.length,cells:['22_75']}:f==='stations.json'?ss:f==='overview.json'?rr.map(w=>({...w,geometry:w.geometry.map(q=>[q.lat,q.lon])})):f==='22_75.json'?rr:null;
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
