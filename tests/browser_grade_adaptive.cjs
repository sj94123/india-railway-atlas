// Runs the exact same synthetic assertions against the actual page's loaded topology engine.
async function runGradeAdaptive(){
 const T=window.AtlasTopology, cases=[];
 const assert=Object.assign((v,msg)=>{if(!v)throw Error(msg||'assertion failed');},{
 ok(v,msg){if(!v)throw Error(msg||'expected truthy value');},
 equal(a,b,msg){if(!Object.is(a,b))throw Error((msg||'strict equality')+': '+JSON.stringify(a)+' !== '+JSON.stringify(b));},
 notEqual(a,b,msg){if(Object.is(a,b))throw Error((msg||'strict inequality')+': '+JSON.stringify(a));},
 match(a,b,msg){if(typeof a!=='string'||!b.test(a))throw Error((msg||'pattern mismatch')+': '+String(a));}
 });
 const test=(name,run)=>cases.push({name,run});
function explicitClaims(manifest,rows,attachments){
 assert.equal(manifest.fixture,true,'only synthetic fixture associations');
 const filt=manifest.inputEvidence.filteredInputSha256,source='a'.repeat(64),stations={},nodes={};
 for(const [s,nodeId] of attachments){
  assert(s.osm_type==='node'||s.osm_type==='way'||s.osm_type==='relation');
  const id=String(nodeId),incidences=[];let point=null;const seen=new Set();
  for(const w of rows){
   for(let i=0;i<w.geometry.length;i++){
    const p=w.geometry[i];if(p.nodeId!==id)continue;
    assert(!point||point.lat===p.lat&&point.lon===p.lon,'fixture stop node coordinate mismatch');point=p;
    const key=w.id+':'+p.vertexIndex;if(seen.has(key))continue;seen.add(key);
    // Caller must provide complete raw runs at this stop, not inferred endpoints of a split run.
    incidences.push({wayId:w.id,nodeIndex:p.vertexIndex,previousNode:w.geometry[i-1]?.nodeId??null,nextNode:w.geometry[i+1]?.nodeId??null,tags:{...w.tags}});
   }
  }
  assert(point&&incidences.length,'explicit synthetic stop absent');
  stations[String(s.id)]={status:'explicit-claim-pending-incidence',claims:[{reasons:[],stationMembers:[{sourceId:String(s.id),type:s.osm_type,role:'station',tags:s.tags}],stopMembers:[{nodeId:id,role:'stop',tags:{railway:'stop'},location:[point.lon,point.lat]}]}]};nodes[id]=incidences;
 }
 return {...manifest,stationAssociationClaims:{schemaVersion:1,sourceSha256:source,filteredInputSha256:filt,stations},stationRoutingIncidence:{schemaVersion:1,sourceSha256:source,filteredInputSha256:filt,nodes}};
}

{
const make=(id,pts,tags={})=>({id,run:0,tags:{railway:'rail',gauge:'1676',network:'IR',...tags},geometry:pts.map((p,i)=>({nodeId:String(p[0]),lat:p[1],lon:p[2],vertexIndex:i}))});
const station=p=>({id:String(p[0]),osm_type:'node',lat:p[1],lon:p[2],tags:{network:'IR',gauge:'1676'}});
const marker=cells=>({topologySchemaVersion:2,restrictionEvidenceVersion:1,fixture:true,generated:'2026-01-01',cells,inputEvidence:{filteredInputSha256:'b'.repeat(64)}});
const manifest=(cells,rows,claims)=>explicitClaims(marker(cells),rows,claims);
const index=rows=>{const tiles={};for(const w of rows){const ys=w.geometry.map(p=>p.lat),xs=w.geometry.map(p=>p.lon);for(let y=Math.floor(Math.min(...ys));y<=Math.floor(Math.max(...ys));y++)for(let x=Math.floor(Math.min(...xs));x<=Math.floor(Math.max(...xs));x++)(tiles[y+'_'+x]??=[]).push(w);}return tiles;};
const a=[1,20.1,70.1],b=[2,24.1,75.1],c=[3,20.1,80.1],d=[4,24.2,75.2];
const bridge=make(1,[a,b],{bridge:'yes',layer:'1'}),tunnel=make(2,[b,c],{tunnel:'yes',layer:'-1'}),extra=make(3,[b,d]);
async function run(rows,options={},drop=[]){const tiles=index(rows),calls=[];let active=true;const m=manifest(Object.keys(tiles).filter(k=>!drop.includes(k)),rows,[[station(a),'1'],[station(c),'3']]);const result=await T.loadRoute(m,station(a),station(c),async k=>{calls.push(k);if(options.cancel&&k==='24_75')active=false;return tiles[k];},{limit:options.limit??48,active:()=>active});return {result,calls};}
test('delayed and unseen grade incidence, original exact path, cap/missing/cancel',async()=>{
 const negative=await run([bridge,tunnel,extra]),positive=await run([bridge,tunnel]),bounded=await run([bridge,tunnel],{limit:8}),missing=await run([bridge,tunnel],{},['24_75']),cancelled=await run([bridge,tunnel],{cancel:true});
 const ungraded=make(2,[b,c]),hiddenTunnel=make(3,[b,d],{tunnel:'yes',layer:'-1'}),unseen=await run([bridge,ungraded,hiddenTunnel]),plain=await run([make(1,[a,b]),ungraded]),plainCap=await run([make(1,[a,b]),ungraded],{limit:8});
 for(const r of [negative,unseen]){assert.notEqual(r.result.status,'ok');assert.ok(r.calls.includes('24_75'));assert.ok(r.result.gradeConflicts.nodes.includes('2'));}
 assert.equal(positive.result.status,'ok');assert.equal(positive.calls[8],'24_75');assert.equal(positive.calls.length,9);assert.equal(JSON.stringify(positive.result.points),JSON.stringify([a,b,c].map(p=>p.slice(1))));
 for(const r of [bounded,missing,plainCap]){assert.equal(r.result.status,'incomplete');assert.equal(r.result.detail,'grade-incidence-incomplete');}assert.equal(bounded.calls.length,8);assert.equal(cancelled.result.status,'cancelled');assert.ok(cancelled.calls.includes('24_75'));assert.equal(plain.result.status,'ok');assert.ok(plain.calls.includes('24_75'));
});
test('section boundary with exact synthetic stop claims',async()=>{const x=[11,22.99,75.99],y=[12,23,76],z=[13,23.01,75.99],q=[14,23.02,76.01];const l=make(11,[x,y],{bridge:'yes',layer:'1'}),r=make(12,[y,z],{tunnel:'yes',layer:'-1'}),e=make(13,[y,q]);const point={lat:22.995,lon:75.995};const ss=[station(x),station(z)];const load=async(rows,drop=[])=>{const ts=index(rows);return T.loadSection(manifest(Object.keys(ts).filter(k=>!drop.includes(k)),rows,[[ss[0],'11'],[ss[1],'13']]),ss,l,point,async k=>ts[k]);};const good=await load([l,r]),bad=await load([l,r,e]),missing=await load([l,r],['23_76']);assert.equal(good.status,'ok');assert.equal(good.edgeId,'11:0:0');assert.notEqual(bad.status,'ok');assert.ok(bad.gradeConflicts.nodes.includes('12'));assert.equal(missing.status,'incomplete');assert.equal(missing.detail,'grade-incidence-incomplete');});
test('original projected section refuses unverified ownership; exact endpoint boundary 601 not closer 603',async()=>{const start=[21,20.1,70.1],join=[22,20.1,70.11],far=[23,24.1,75.1],click=make(21,[start,join]),long=make(22,[join,far],{bridge:'yes',layer:'1'}),projected={id:'osm-way-999',osm_type:'way',lat:20.108,lon:70.11998,tags:{network:'IR',gauge:'1676'}};const ts=index([click,long]);const m=manifest(Object.keys(ts),[click,long],[[station(start),'21']]);const result=await T.loadSection(m,[station(start),projected],click,{lat:20.1,lon:70.105},async k=>ts[k]);assert.notEqual(result.status,'ok');
 const s={id:601,osm_type:'node',lat:22.7,lon:75.99995,tags:{network:'IR'}},z={id:604,osm_type:'node',lat:22.71,lon:75.99,tags:{network:'IR'}},real=[601,22.7,76.00005],east=[602,22.71,76.00005],west=[603,22.7,75.9999],dest=[604,z.lat,z.lon];const ways=[make(701,[east,dest]),make(702,[west,dest]),make(703,[real,east])],data={'22_75':ways.slice(0,2),'22_76':[ways[0],ways[2]]},mm=manifest(Object.keys(data),ways,[[s,'601'],[z,'604']]);const calls=[];const load=k=>{calls.push(k);return Promise.resolve(data[k]);};const p=await T.loadRoute(mm,s,z,load),rev=await T.loadRoute({...mm,cells:[...mm.cells].reverse()},s,z,load),partial=await T.loadRoute(mm,s,z,load,{limit:1}),area=await T.loadRoute(mm,{...s,id:'osm-way-999',osm_type:'way'},z,load);assert.equal(p.status,'ok');assert.equal(p.endpointTiles,2);assert.ok(calls.includes('22_75')&&calls.includes('22_76'));assert.equal(JSON.stringify(p.points),JSON.stringify([real,east,dest].map(p=>p.slice(1))));assert.equal(JSON.stringify(rev.points),JSON.stringify(p.points));assert.match(p.attachments[0].mode,/OSM explicit/);assert.equal(partial.status,'incomplete');assert.equal(partial.detail,'endpoint-neighborhood-incomplete');assert.equal(area.status,'attachment-unresolved');});
test('distinct section edge-incidence fixture retains distant endpoint dependency (not projected ownership)',async()=>{
 const start=[21,20.1,70.1],join=[22,20.1,70.11],far=[23,24.1,75.1],click=make(21,[start,join],{bridge:'yes',layer:'1'}),long=make(22,[join,far],{bridge:'yes',layer:'1'}),third=make(23,[far,[24,24.2,75.2]],{tunnel:'yes',layer:'-1'}),fourth=make(24,[far,[25,24.2,75.0]]),ss=[station(start),station(join)],point={lat:20.1,lon:70.105};
 async function go(rows,options={}){const ts=index(rows),calls=[];let active=true;const result=await T.loadSection(manifest(Object.keys(ts),rows,[[ss[0],'21'],[ss[1],'22']]),ss,click,point,async k=>{calls.push(k);if(options.cancel&&k==='24_75')active=false;return ts[k];},{limit:options.limit??48,active:()=>active});return {result,calls};}
 const good=await go([click,long]),bad=await go([click,long,third,fourth]),cap=await go([click,long],{limit:1}),cancel=await go([click,long],{cancel:true});
 assert.equal(good.result.status,'ok');assert.equal(good.result.edgeId,'21:0:0');assert.ok(good.calls.includes('24_75'));assert.ok(good.result.incidenceNodes.some(p=>p.nodeId==='23'));assert.notEqual(bad.result.status,'ok');assert.ok(bad.result.gradeConflicts.nodes.includes('23'));assert.ok(bad.calls.includes('24_75'));assert.equal(cap.result.status,'incomplete');assert.equal(cap.result.detail,'grade-incidence-incomplete');assert.equal(cancel.result.status,'cancelled');assert.ok(cancel.calls.includes('24_75'));
});
test('bounded 48 tile expansion retains both verified disconnected endpoints; old empty graph fails closed earlier',async()=>{
 const aa=[501,20.5,70.5],bb=[502,29.5,79.5],A=station(aa),B=station(bb),left=make(801,[aa,[503,20.5,70.51]]),right=make(802,[[504,29.5,79.49],bb]),cells=Array.from({length:100},(_,i)=>(20+Math.floor(i/10))+'_'+(70+i%10)),calls=[];const m=manifest(cells,[left,right],[[A,'501'],[B,'502']]);
 const r=await T.loadRoute(m,A,B,async k=>{calls.push(k);return k==='20_70'?[left]:k==='29_79'?[right]:[];});assert.equal(r.status,'incomplete');assert.equal(r.endpointTiles,2);assert.equal(r.loaded,48);assert.equal(calls.length,48);assert.ok(calls.slice(0,2).includes('20_70')&&calls.slice(0,2).includes('29_79'));
 const emptyCalls=[];const old=await T.loadRoute(marker(cells),A,B,async k=>{emptyCalls.push(k);return []});assert.equal(old.status,'attachment-unresolved');assert.ok(emptyCalls.length<48);
});
test('six retained real grade runs: explicit track choices, original tags unchanged, not station claims',async()=>{
 const gradeExcerpt=[[82624610,{"name":"Mumbai - Delhi Railway","railway":"rail","gauge":"1676","electrified":"contact_line","voltage":"25000","frequency":"50","maxspeed":"130","usage":"main","tunnel":"yes","layer":"-1"},[["1149274188",20.410807,72.913499],["1519091071",20.401256,72.912244],["6960351422",20.383298,72.90993],["11815136854",20.379315,72.909417],["11815158180",20.377898,72.909231],["11815158183",20.37763,72.909194],["12137904333",20.372724,72.908571],["6960351426",20.369154,72.908118],["5566618658",20.367043,72.907853],["11815136867",20.366911,72.907839],["11815136860",20.363759,72.907427]]],[99363006,{"name":"Mumbai - Delhi Railway","railway":"rail","gauge":"1676","electrified":"contact_line","voltage":"25000","frequency":"50","maxspeed":"130","usage":"main","bridge":"yes","layer":"1"},[["1149274314",20.410973,72.913521],["1149274188",20.410807,72.913499]]],[277886224,{"railway":"rail","gauge":"1676","electrified":"contact_line","voltage":"25000","frequency":"50","usage":"main","tunnel":"yes","layer":"-1"},[["2823303649",28.653735,77.32002],["2823303643",28.653219,77.319378]]],[662315643,{"railway":"rail","gauge":"1676","electrified":"contact_line","voltage":"25000","frequency":"50","usage":"main","bridge":"yes","layer":"1"},[["6200574413",28.652934,77.319052],["2823303642",28.653041,77.31916],["7476804617",28.653132,77.319266],["2823303643",28.653219,77.319378]]],[1326221652,{"name":"Bhairabi Sairang Railway Link","railway":"rail","gauge":"1676","electrified":"construction","usage":"main","tunnel":"yes","layer":"-1"},[["3011847830",24.187469,92.539707],["12270681433",24.18833,92.539847],["12270681432",24.188756,92.539931],["12270681434",24.189165,92.540035]]],[1326221653,{"name":"Bhairabi Sairang Railway Link","railway":"rail","gauge":"1676","electrified":"construction","usage":"main","bridge":"yes","layer":"1"},[["12270681434",24.189165,92.540035],["12442401963",24.189357,92.540079]]]];
 for(let i=0;i<gradeExcerpt.length;i+=2){const rows=gradeExcerpt.slice(i,i+2).map(([id,tags,pts])=>({id,run:0,tags,geometry:pts.map((q,j)=>({nodeId:String(q[0]),lat:q[1],lon:q[2],vertexIndex:j}))})),[x,y]=rows;const endpoints=[x,y].map((w,j)=>[w.geometry[0],w.geometry.at(-1)].find(p=>!rows[1-j].geometry.some(q=>q.nodeId===p.nodeId)));const ss=endpoints.map(p=>station([p.nodeId,p.lat,p.lon]));const ts=index(rows),m=marker(Object.keys(ts));assert.equal(T.route(rows,...ss,{manifest:m}).status,'attachment-unresolved');const choices=await T.loadAnchorChoices(m,...ss,async k=>ts[k]);assert.equal(choices.status,'ok');const selections=choices.choices.map((c,j)=>{const w=rows[j],end=endpoints[j],edgeIdx=end.vertexIndex===0?0:end.vertexIndex-1;const pick=c.candidates.find(q=>q.selection.edgeId===`${w.id}:0:${edgeIdx}`);assert.ok(pick);return pick.selection;});const r=T.route(rows,...ss,{manifest:m,snapshot:selections[0].snapshot,selections});assert.equal(r.status,'ok');assert.equal(JSON.stringify([...new Set(r.ways.map(w=>w.id))].sort((a,b)=>a-b)),JSON.stringify(rows.map(w=>w.id).sort((a,b)=>a-b)));assert.equal(JSON.stringify(r.gradeConflicts),JSON.stringify({nodes:[],ways:[],edges:[]}));assert.equal(r.unknownNetwork,true);assert.ok(r.attachments.every(a=>a.mode==='provisional user-selected track'));}
});
test('original early ambiguity still loads far raw incidence before refusal; selected restored short route only',async()=>{
 const A={id:'osm-way-901',osm_type:'way',lat:22.70005,lon:75.8502,tags:{network:'IR'}},B={id:4,osm_type:'node',lat:22.7001,lon:75.86,tags:{network:'IR'}},short=make(101,[[3,22.7001,75.85],[4,22.7001,75.86]]),near=make(102,[[1,22.7,75.85],[2,22.7,75.86]]),long=make(103,[[1,22.7,75.85],[5,22.7,90.1]],{bridge:'yes'}),hidden=make(104,[[6,22.71,90.1],[5,22.7,90.1],[7,22.69,90.1]],{tunnel:'yes'}),cells=Array.from({length:55},(_,i)=>'22_'+(75+i));
 async function run(w,extra=[],limit=48,drop=[],cancel=false){const calls=[];let bytes=0,active=true;const m=manifest(cells.filter(k=>!drop.includes(k)),[short,w,...extra],[[B,'4']]);const fetch=async k=>{calls.push(k);const x=Number(k.split('_')[1]),rows=[...(x===75?[short]:[]),...(x>=75&&x<=(w===long?90:75)?[w]:[]),...(x===90?extra:[])];bytes+=JSON.stringify(rows).length;if(cancel&&x===90)active=false;return rows;};const r=await T.loadRoute(m,A,B,fetch,{limit,active:()=>active});return {r,calls,bytes,m,fetch};}
 const stable=await run(near),far=await run(long),restored=await run(long,[hidden]),cap=await run(long,[],8),missing=await run(long,[],48,['22_90']),cancel=await run(long,[],48,[],true);
 for(const x of [stable,far,restored])assert.equal(x.r.status,'attachment-unresolved');assert.equal(stable.calls.length,8);assert.ok(stable.bytes<2000);assert.equal(far.calls[8],'22_90');assert.equal(far.calls.length,9);assert.equal(restored.calls[8],'22_90');assert.ok(restored.r.gradeConflicts.nodes.includes('5'));assert.equal(cap.r.detail,'grade-incidence-incomplete');assert.equal(cap.calls.length,8);assert.equal(missing.r.detail,'grade-incidence-incomplete');assert.equal(cancel.r.status,'cancelled');assert.ok(cancel.calls.includes('22_90'));
 const choices=await T.loadAnchorChoices(restored.m,A,B,restored.fetch);assert.equal(choices.status,'ok');const picks=choices.choices[0].candidates;assert.equal(picks.length,1);assert.equal(picks[0].selection.edgeId,'101:0:0');const selected=await T.loadRoute(restored.m,A,B,restored.fetch,{selections:[picks[0].selection,null]});assert.equal(selected.status,'ok');assert.ok(selected.points.every(p=>Math.abs(p[0]-22.7001)<1e-9));assert.equal(selected.attachments[0].mode,'provisional user-selected track');
});
test('original ambiguous local station group: no automatic confidence; deliberate directional track choices',async()=>{
 const a=[1,22.7,75.850],b=[2,22.7,75.852],c=[3,22.70012,75.850],d=[4,22.70012,75.852],z=[5,22.70012,75.862],west=[6,22.7,75.84],A={...station([0,22.70006,75.851]),id:'area',osm_type:'way'},Z=station(z),W=station(west),S=station(a),one=make(1,[a,b]),two=make(2,[c,d]),cross=make(3,[b,d],{service:'crossover'}),east=make(4,[d,z]),w=make(5,[west,a]),rows=[one,two,cross,east,w];const variants=[rows,[one,two,east,w],[one,two,make(3,[b,d]),east,w],[one,two,make(3,[b,d],{service:'crossover',gauge:'1000'}),east,w],[one,two,make(3,[b,d],{service:'crossover',gauge:''}),east,w],[one,make(2,[c,d],{bridge:'yes',layer:'1'}),cross,east,w],[one,two,make(3,[b,[9,22.71,75.852],d],{service:'crossover'}),east,w]];
 for(const xs of variants){const m=manifest(['22_75'],xs,[[Z,'5'],[W,'6']]);assert.equal(T.route(xs,A,Z,{manifest:m}).status,'attachment-unresolved');}
 const ts=index(rows),m=manifest(Object.keys(ts),rows,[[Z,'5'],[W,'6'],[S,'1']]);const choices=await T.loadAnchorChoices(m,A,Z,async k=>ts[k]);const pick=id=>{const p=choices.choices[0].candidates.find(x=>x.selection.edgeId===id);assert.ok(p);return p.selection;};const eastPick=pick('2:0:0'),westPick=pick('1:0:0');const route=(from,to,selections=[])=>T.route(rows,from,to,{manifest:m,selections,snapshot:eastPick.snapshot});const positive=route(A,Z,[eastPick,null]),reverse=route(Z,A,[null,eastPick]),opposing=route(A,W,[westPick,null]),direct=route(S,Z);for(const r of [positive,reverse,opposing,direct])assert.equal(r.status,'ok');assert.ok(positive.points.every(p=>Math.abs(p[0]-22.70012)<1e-10));assert.ok(opposing.points.every(p=>Math.abs(p[0]-22.7)<1e-10));assert.ok(Math.abs(positive.km-reverse.km)<1e-9);assert.ok(direct.incidenceNodes.some(p=>p.nodeId==='2'));assert.ok(direct.ways.some(w=>w.id===3));assert.equal(positive.attachments[0].mode,'provisional user-selected track');assert.equal(reverse.attachments[1].mode,'provisional user-selected track');assert.notEqual(T.section(rows,[A,Z],east,{lat:22.70012,lon:75.857},m).status,'ok');
 const verifiedSection=T.section(rows,[S,Z],east,{lat:22.70012,lon:75.857},m);assert.equal(verifiedSection.status,'ok');assert.equal(verifiedSection.edgeId,'4:0:0');
 for(const [i,xs] of variants.entries()){const vm=manifest(['22_75'],xs,[[S,'1'],[Z,'5']]);const r=T.route(xs,S,Z,{manifest:vm});if(i===0)assert.equal(r.status,'ok');if(i===1||i===3)assert.equal(r.status,'no-path','verified endpoint disconnected/gauge variant '+i);}

});

}
{
const pt=(id,lat,lon,vertexIndex)=>({nodeId:String(id),lat,lon,vertexIndex});
const way=(id,points,tags={},run=0)=>({id,run,type:'way',tags:{railway:'rail',gauge:'1676',...tags},geometry:points.map((p,i)=>pt(...p,run+i))});
const a=[101,22.70,75.85],b=[102,22.70,75.86],c=[103,22.71,75.86],d=[104,22.71,75.88];
const station=(p,ref)=>({id:p[0],osm_type:'node',lat:p[1],lon:p[2],tags:{railway:'station',network:'IR',name:ref,'railway:ref':ref}});
const stations=[station(a,'G'),station(d,'JBP')];
const main=[way(10,[a,b],{network:'IR'}),way(11,[b,c],{service:'crossover'}),way(12,[c,d],{network:'IR'})];

const manifest={topologySchemaVersion:2,restrictionEvidenceVersion:1,fixture:true,generated:'2026-01-01',cells:['22_75'],inputEvidence:{filteredInputSha256:'b'.repeat(64)}};
function graphManifest(rows,ss=stations){return explicitClaims(manifest,rows,ss.flatMap(s=>String(s.id)==='101'?[[s,'101']]:String(s.id)==='104'?[[s,'104']]:[]));}

const make=way,bridge=make(201,[a,b],{bridge:'yes',layer:'1',network:'IR'}),tunnel=make(202,[b,c],{tunnel:'yes',layer:'-1'}),crossing=make(203,[[901,22.69,75.86],b,c],{tunnel:'yes',layer:'-1'}),extra=make(204,[b,[903,22.69,75.86]]),contradictory=make(205,[b,c],{bridge:'yes',tunnel:'yes'}),unrelated=make(206,[[910,23.1,76.2],[911,23.1,76.21]],{bridge:'yes',tunnel:'yes'});
const route=rows=>T.route(rows,...stations,{manifest:graphManifest(rows)});
test('original synthetic grade transitions and conflict isolation through explicit stop evidence',()=>{
 const rows=[bridge,tunnel,main[2]],positive=route(rows),interior=route([bridge,crossing,main[2]]),multi=route([bridge,tunnel,extra,main[2]]),bad=route([bridge,contradictory,main[2]]),clean=route([...main,unrelated]);
 assert.equal(positive.status,'ok');for(const r of [interior,multi,bad])assert.notEqual(r.status,'ok');for(const r of [interior,multi])assert.ok(r.gradeConflicts.nodes.includes(String(b[0])));assert.ok(bad.gradeConflicts.ways.includes('205:0'));assert.equal(clean.status,'ok');assert.ok(clean.gradeConflicts.edges.includes('206:0:0'));
 const s=T.section(rows,stations,bridge,{lat:22.7,lon:75.855},graphManifest(rows));assert.equal(s.status,'ok');assert.equal(s.edgeId,'201:0:0');
});

}

 const results=[];for(const c of cases){await c.run();results.push(c.name);}return results;
}
module.exports={runGradeAdaptive};
