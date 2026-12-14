'use strict';
// Independent, read-only diagnostic. Run only against an independently verified staged bundle.
// No workflow, source, acceptance thresholds or production state are changed.
function local(p,at){
 const rad=Math.PI/180;
 return [(p.lon-at.lon)*111195*Math.cos(at.lat*rad),(p.lat-at.lat)*111195];
}
function project(p,a,b){
 const dx=b[0]-a[0],dy=b[1]-a[1],l=dx*dx+dy*dy;
 if(!l)return {distance:Math.hypot(p[0]-a[0],p[1]-a[1]),t:0};
 const t=Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/l));
 return {distance:Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy),t};
}
function crossing(a,b,tangent,half=35){
 const len=Math.hypot(b[0]-a[0],b[1]-a[1]);
 if(!len)return null;
 const [tx,ty]=tangent,along=p=>p[0]*tx+p[1]*ty,across=p=>-p[0]*ty+p[1]*tx;
 const u=along(a),v=along(b),du=v-u;
 if(Math.abs(du)/len<Math.cos(Math.PI/6)||u*v>0)return null;
 const t=-u/du,offset=across(a)+t*(across(b)-across(a));
 return Math.abs(offset)<=half?offset:null;
}
function selfTest(){
 const check=(v,msg)=>{if(!v)throw Error(msg);};
 check(crossing([-10,4],[10,4],[1,0])===4,'parallel crossing');
 check(crossing([10,-4],[-10,-4],[1,0])===-4,'reverse crossing');
 check(crossing([-10,0],[10,0],[1,0])===0,'zero offset');
 check(crossing([-10,36],[10,36],[1,0])===null,'width exclusion');
 check(crossing([1,-10],[2,10],[1,0])===null,'no crossing');
 check(crossing([-1,-10],[1,10],[1,0])===null,'angle exclusion');
 check(crossing([0,0],[0,0],[1,0])===null,'degenerate exclusion');
 check(crossing([0,3],[10,3],[1,0])===3,'endpoint crossing remains raw edge evidence');
 check(project([0,2],[-1,0],[1,0]).distance===2,'projection');
 check(project([3,0],[-1,0],[1,0]).t===1,'clamped projection');
 return 10;
}
const CASES=[
  {
    "pair": [
      "KIR",
      "KUQ"
    ],
    "ids": [
      "2671308805",
      "1313338631"
    ],
    "reference": "PIB 2295056, 2026-08-05: Katihar–Kuretha doubling 11 km commissioned",
    "points": []
  },
  {
    "pair": [
      "KIR",
      "SI"
    ],
    "ids": [
      "2671308805",
      "3884777421"
    ],
    "reference": "PIB 2295056, 2026-08-05: Katihar–Sonaili doubling 17 km commissioned",
    "points": [
      [
        25.559589,
        87.591121,
        60733928,
        10
      ],
      [
        25.570139,
        87.634357,
        60733924,
        0
      ],
      [
        25.586398,
        87.675332,
        60733924,
        9
      ]
    ]
  },
  {
    "pair": [
      "CUR",
      "RTGH"
    ],
    "ids": [
      "360366353",
      "811343831"
    ],
    "reference": "PIB 2239704, 2026-03-13: Churu–Ratangarh doubling 43 km commissioned",
    "points": [
      [
        28.22077,
        74.88857,
        661995360,
        75
      ],
      [
        28.165446,
        74.796551,
        661995360,
        54
      ],
      [
        28.105033,
        74.708014,
        661995360,
        36
      ]
    ]
  },
  {
    "pair": [
      "DBD",
      "RK"
    ],
    "ids": [
      "1216076123",
      "5737210182"
    ],
    "reference": "PIB 2239704, 2026-03-13: Deoband–Roorkee new line 27 km commissioned; endpoint identity not substituted",
    "points": []
  },
  {
    "pair": [
      "GIMB",
      "AI"
    ],
    "ids": [
      "7105222184",
      "7105222186"
    ],
    "reference": "PIB 2239704, 2026-03-13: Gandhidham–Adipur quadrupling 21 km; project scope differs from station chord, do not score as count failure",
    "points": [
      [
        23.084634,
        70.138766,
        760579683,
        15
      ],
      [
        23.085536,
        70.115167,
        760579683,
        5
      ],
      [
        23.081304,
        70.091802,
        760579642,
        2
      ]
    ]
  }
];
const NEGATIVES=[99362569,99362571,112488717,506552415,506552416,506552417,506552418,506552419,130590491,130590492];
async function main(){
 const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),vm=require('node:vm'),assert=require('node:assert/strict');
 if(process.argv[2]==='--self-test'){console.log('PASS '+selfTest()+' geometry helper checks');return;}
 const [root,expectedBinding]=process.argv.slice(2);
 assert(root&&/^[0-9a-f]{64}$/.test(expectedBinding||''),'usage: node tools/fresh_corridor_replay.cjs extracted-bundle reviewed-binding-sha256');
 const hash=b=>crypto.createHash('sha256').update(b).digest('hex'),digest=x=>hash(JSON.stringify(x));
 const bytes=fs.readFileSync(path.join(root,'candidate-binding.json')),binding=JSON.parse(bytes);
 assert.equal(hash(bytes),expectedBinding,'externally reviewed binding digest required');
 assert.equal(binding.candidateCommit,'a2835f2fde91b30a8cd92645c687e25a7c7cac54');
 assert.equal(binding.status,'staged-not-accepted');
 function read(name){
  assert(/^(?:manifest|stations|[0-9]+_[0-9]+)\.json$/.test(name),'unexpected file');
  const k='snapshot/'+name,b=fs.readFileSync(path.join(root,k)),m=binding.files[k];
  assert(m,k);assert.equal(b.length,m.bytes,k);assert.equal(hash(b),m.sha256,k);
  return JSON.parse(b);
 }
 const manifest=read('manifest.json'),stations=read('stations.json'),claims=manifest.stationAssociationClaims;
 assert.equal(manifest.fixture,false);assert.equal(manifest.prototype,true);assert.equal(manifest.topologySchemaVersion,2);
 assert.equal(manifest.stations,stations.length);assert.equal(claims.stationCount,stations.length);
 assert.equal(claims.sourceSha256,binding.source.sha256);
 const engine=fs.readFileSync(path.join(__dirname,'../topology.js'));
 assert.equal(crypto.createHash('sha1').update('blob '+engine.length+'\0').update(engine).digest('hex'),'6ea807c8d140ad2df28aed7e08f35b74c6f48a3e','engine differs from approved candidate');
 const ctx={window:{}};vm.runInNewContext(engine.toString(),ctx);const T=ctx.window.AtlasTopology;
 const ids=new Map(stations.map(s=>[String(s.id),s]));assert.equal(ids.size,stations.length);
 const cells=new Set(manifest.cells),cache=new Map();
 async function tile(k){
  assert(cells.has(k),k);
  if(cache.has(k)){const v=cache.get(k);cache.delete(k);cache.set(k,v);return v;}
  const v=read(k+'.json');cache.set(k,v);if(cache.size>8)cache.delete(cache.keys().next().value);return v;
 }
 const report={status:'diagnostic-only-not-accepted',candidateCommit:binding.candidateCommit,bindingSha256:expectedBinding,source:binding.source,engineSha256:hash(engine),references:["https://www.pib.gov.in/PressReleseDetailm.aspx?PRID=2295056&lang=2&reg=48","https://www.pib.gov.in/PressReleasePage.aspx?PRID=2239704"],method:"fixed IDs and historical probes; OSM raw edge intersections are not physical track counts, official project scope or browser evidence; no provisional selection chosen",pairs:[],lifecycleNegatives:[]};
 const edge=(w,j)=>({wayId:w.id,run:w.run,vertexIndex:w.geometry[j].vertexIndex,nodes:[w.geometry[j].nodeId,w.geometry[j+1].nodeId],tags:w.tags,lifecycle:T.lifecycle(w.tags),network:T.networkScope(w.tags).scope});
 function summary(r,source){
  if(r.status!=='ok')return {status:r.status,detail:r.detail||null,loaded:r.loaded};
  assert(r.loaded<=48&&r.km>0&&Number.isFinite(r.km));assert.equal(r.points.length-1,r.ways.length);
  const edges=[],unmatched=[];
  for(let i=0;i<r.ways.length;i++){
   const w=r.ways[i],raw=source.get(T.key(w));assert(raw,'route step missing from delivered source');
   assert.equal(digest(w.geometry),digest(raw.geometry),'route source geometry changed');
   assert.equal(T.lifecycle(raw.tags),'operational');assert(!T.networkScope(raw.tags).blocked);
   const p={lat:r.points[i][0],lon:r.points[i][1]},q={lat:r.points[i+1][0],lon:r.points[i+1][1]},qxy=local(q,p),matches=[];
   for(let j=0;j<raw.geometry.length-1;j++){
    const a=local(raw.geometry[j],p),b=local(raw.geometry[j+1],p);
    if(project([0,0],a,b).distance<=.01&&project(qxy,a,b).distance<=.01)matches.push(edge(raw,j));
   }
   if(matches.length===1)edges.push(matches[0]);
   else {edges.push(null);unmatched.push({step:i,wayId:w.id,run:w.run,matches:matches.map(e=>e.vertexIndex)});}
  }
  return {status:'ok',km:r.km,loaded:r.loaded,attachments:r.attachments,unknownGauge:r.unknownGauge,unknownNetwork:r.unknownNetwork,geometrySha256:digest(r.points),sourceEdgeEvidence:unmatched.length?'ambiguous-or-unmatched':'unique-per-step',unmatched,edges};
 }
 function sectionSummary(s){
  if(s.status!=='ok')return {status:s.status,loaded:s.loaded,detail:s.detail||null,individualSegmentFallbackExpected:true};
  assert(s.km>0&&Number.isFinite(s.km)&&s.loaded<=48&&s.points.length>1);
  return {status:'ok',stationIds:[String(s.a.id),String(s.b.id)],km:s.km,edgeId:s.edgeId,loaded:s.loaded,attachments:s.attachments,unknownGauge:s.unknownGauge,unknownNetwork:s.unknownNetwork,geometrySha256:digest(s.points),individualSegmentFallbackExpected:false};
 }
 async function probe(spec){
  const [lat,lon,way,index]=spec,at={lat,lon},rows=[],checked=[];
  const dy=.002,dx=dy/Math.cos(lat*Math.PI/180);
  for(let y=Math.floor(lat-dy);y<=Math.floor(lat+dy);y++)for(let x=Math.floor(lon-dx);x<=Math.floor(lon+dx);x++){
   const k=y+'_'+x;checked.push({tile:k,present:cells.has(k)});if(cells.has(k))rows.push(...await tile(k));
  }
  const unique=T.unique(rows),refs=[];
  for(const w of unique)if(w.id===way)for(let j=0;j<w.geometry.length-1;j++)if(w.geometry[j].vertexIndex===index)refs.push([w,j]);
  const out={point:at,historicalWayId:way,historicalVertexIndex:index,checkedTiles:checked};
  if(refs.length!==1)return {...out,status:'reference-missing-or-ambiguous',referenceCount:refs.length};
  const [ref,j]=refs[0],a=local(ref.geometry[j],at),b=local(ref.geometry[j+1],at),d=project([0,0],a,b).distance,len=Math.hypot(b[0]-a[0],b[1]-a[1]);
  out.reference=edge(ref,j);out.referenceDistanceM=d;
  if(d>5||!len)return {...out,status:'reference-shifted-or-degenerate'};
  const tangent=[(b[0]-a[0])/len,(b[1]-a[1])/len],hits=[];
  for(const w of unique)for(let i=0;i<w.geometry.length-1;i++){
   const v=crossing(local(w.geometry[i],at),local(w.geometry[i+1],at),tangent);
   if(v===null)continue;
   const e=edge(w,i),g=String(w.tags?.gauge||'').split(';').map(x=>x.trim());
   hits.push({...e,offsetM:v,operationalBroadOrUnknown:e.lifecycle==='operational'&&!T.networkScope(w.tags).blocked&&!w.tags?.service&&(!w.tags?.gauge||g.includes('1676'))});
  }
  out.status='raw-source-crossings';out.hits=hits;
  out.rawOperationalBroadOrUnknownEdgeHits=hits.filter(x=>x.operationalBroadOrUnknown).length;
  // A click on the original fixed edge is independent of route success. This is engine section tracing, not browser interaction.
  out.section=sectionSummary(await T.loadSection(manifest,stations,ref,at,tile));
  return out;
 }
 for(const spec of CASES){
  const row={pair:spec.pair,stationIds:spec.ids,officialReference:spec.reference,probes:[]};report.pairs.push(row);
  const [a,b]=spec.ids.map(id=>ids.get(id));
  if(!a||!b)row.status='identity-missing';
  else if([a,b].some((s,i)=>{const codes=[s.tags?.ref,s.tags?.['railway:ref']].filter(Boolean);return !codes.length||codes.some(c=>c!==spec.pair[i]);}))row.status='identity-code-changed-or-conflicting';
  else{
   row.status='identity-matched';row.claims=spec.ids.map(id=>claims.stations[id]||null);
   row.stationEvidence=[a,b].map(s=>({id:String(s.id),lat:s.lat,lon:s.lon,tags:s.tags}));
   const choices=await T.loadAnchorChoices(manifest,a,b,tile);
   row.choices={status:choices.status,loaded:choices.loaded,endpoints:choices.choices?.map(c=>({status:c.status,candidates:c.candidates.map(x=>x.selection)}))};
   row.automatic=[];
   for(const [x,y] of [[a,b],[b,a]]){
    const source=new Map();
    const r=await T.loadRoute(manifest,x,y,async k=>{const rows=await tile(k);for(const w of T.unique(rows)){const key=T.key(w),old=source.get(key);if(old)assert.equal(digest(old),digest(w),'conflicting tile copies');else source.set(key,w);}return rows;});
    const result=summary(r,source);row.automatic.push(result);
    if(r.status==='ok'&&!row.routeMidpointSection){
     const i=Math.floor(r.ways.length/2),w=r.ways[i],p=r.points[i],q=r.points[i+1],at={lat:(p[0]+q[0])/2,lon:(p[1]+q[1])/2};
     // Probe the traversed step, not an arbitrary middle vertex of its full source run.
     row.routeMidpointSection=result.edges[i]?{clicked:result.edges[i],point:at,...sectionSummary(await T.loadSection(manifest,stations,w,at,tile))}:{status:'midpoint-source-edge-unreconciled',point:at,individualSegmentFallbackExpected:null};
    }
   }
   const [f,r]=row.automatic;
   row.reverseComparison=f.status==='ok'&&r.status==='ok'?{distanceDeltaKm:f.km-r.km,exactReverseSourceEdgeSequence:f.sourceEdgeEvidence==='unique-per-step'&&r.sourceEdgeEvidence==='unique-per-step'?JSON.stringify(f.edges.map(e=>[e.wayId,e.vertexIndex]))===JSON.stringify([...r.edges].reverse().map(e=>[e.wayId,e.vertexIndex])):null}:null;
  }
  for(const p of spec.points)row.probes.push(await probe(p));
 }
 const negativeRows=cells.has('25_87')?T.unique(await tile('25_87')):[];
 const routed=new Set(report.pairs.flatMap(p=>(p.automatic||[]).flatMap(r=>(r.edges||[]).filter(Boolean).map(e=>e.wayId))));
 for(const id of NEGATIVES){
  const rows=negativeRows.filter(w=>w.id===id).map(w=>({run:w.run,tags:w.tags,lifecycle:T.lifecycle(w.tags)}));
  report.lifecycleNegatives.push({historicalWayId:id,tile:'25_87',status:!rows.length?'missing-or-moved':rows.some(w=>w.lifecycle==='operational')?'current-source-changed-review-required':'nonoperational-or-unknown',rows,seenInReconciledAutomaticRoute:routed.has(id)});
 }
 console.log(JSON.stringify(report,null,2));
}
main().catch(e=>{console.error(e);process.exitCode=1;});
