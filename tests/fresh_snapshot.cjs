'use strict';
// Report-only: never replace the reviewed historical oracle or accept a release.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const old=require('./nationwide_replay_oracle.json'),hash=b=>crypto.createHash('sha256').update(b).digest('hex');
const bump=(o,k)=>o[k]=(o[k]||0)+1;
async function main(){
 const root=process.argv[2];assert(root);
 const bytes=fs.readFileSync(path.join(root,'candidate-binding.json')),binding=JSON.parse(bytes);
 assert.equal(binding.status,'staged-not-accepted');
 const verified=new Set();
 function read(name){
  const k='snapshot/'+name,b=fs.readFileSync(path.join(root,k)),m=binding.files[k];
  assert(m,k);if(!verified.has(k)){assert.equal(b.length,m.bytes,k);assert.equal(hash(b),m.sha256,k);verified.add(k);}
  return JSON.parse(b);
 }
 const m=read('manifest.json'),stations=read('stations.json'),claims=m.stationAssociationClaims;
 assert.equal(m.topologySchemaVersion,2);assert.equal(m.fixture,false);assert.equal(m.prototype,true);
 assert.equal(claims.stationCount,stations.length);assert.equal(m.stations,stations.length);assert.equal(claims.sourceSha256,binding.source.sha256);
 const ids=new Map(stations.map(s=>[String(s.id),s]));assert.equal(ids.size,stations.length);
 for(const id of Object.keys(claims.stations))assert(ids.has(id),'unknown retained station '+id);
 const engine=fs.readFileSync(path.join(__dirname,'../topology.js')),ctx={window:{}};
 vm.runInNewContext(engine.toString(),ctx);const T=ctx.window.AtlasTopology,cache=new Map();
 async function tile(k){
  assert(m.cells.includes(k),k);
  if(cache.has(k)){const v=cache.get(k);cache.delete(k);cache.set(k,v);return v;}
  const v=read(k+'.json');cache.set(k,v);if(cache.size>8)cache.delete(cache.keys().next().value);return v;
 }
 const report={status:'review-required-not-accepted',candidateCommit:binding.candidateCommit,source:binding.source,bindingSha256:hash(bytes),engineSha256:hash(engine),stationDenominator:stations.length,coverage:{resolved:0,unresolved:0,noClaim:0,networkBlocked:0},reasons:{},pairs:[],sectionSamples:[]};
 for(const s of stations){
  const row=claims.stations[String(s.id)];
  if(T.networkScope(s.tags).blocked){report.coverage.networkBlocked++;bump(report.reasons,'network-blocked');continue;}
  if(!row){report.coverage.noClaim++;bump(report.reasons,'no-retained-explicit-claim');continue;}
  if(row.status!=='explicit-claim-pending-incidence'){
   report.coverage.unresolved++;bump(report.reasons,'rejected-claim');
   for(const reason of row.reasons||[])bump(report.reasons,'claim:'+reason);continue;
  }
  const x=await T.loadAnchorChoices(m,s,s,tile);
  if(x.status==='ok'&&x.choices[0].status==='ok'){report.coverage.resolved++;bump(report.reasons,'graph-backed-osm-not-official');}
  else{report.coverage.unresolved++;bump(report.reasons,'pending:'+(x.status==='ok'?x.choices[0].status:x.status));}
 }
 assert.equal(Object.values(report.coverage).reduce((a,b)=>a+b,0),stations.length);
 function summary(x){
  assert(typeof x.status==='string');
  if(x.status!=='ok')return {status:x.status,detail:x.detail||null,loaded:x.loaded};
  assert(Number.isFinite(x.km)&&x.km>0);assert(x.loaded<=48);assert(x.points.length>1);
  assert(x.points.every(p=>p.length===2&&p.every(Number.isFinite)));
  return {status:x.status,km:x.km,loaded:x.loaded,attachments:x.attachments,unknownGauge:x.unknownGauge,unknownNetwork:x.unknownNetwork,pointCount:x.points.length};
 }
 for(const [a,b,ea,eb,km,tiles] of old.pairs){
  const x=ids.get(old.stations[a]),y=ids.get(old.stations[b]),p={a,b,stationIds:[old.stations[a],old.stations[b]],historicalKm:km,historicalTileBudget:tiles};
  report.pairs.push(p);
  if(!x||!y){p.status='historical-identity-missing';continue;}
  const code=s=>s.tags['railway:ref']||s.tags.ref;
  if(code(x)!==a||code(y)!==b){p.status='historical-identity-changed';continue;}
  const f=await T.loadRoute(m,x,y,tile),r=await T.loadRoute(m,y,x,tile);p.automatic=[summary(f),summary(r)];
  const c=await T.loadAnchorChoices(m,x,y,tile);
  p.choices=c.status==='ok'?c.choices.map(v=>({status:v.status,count:v.candidates.length})):c.status;
  let selected;
  if(c.status==='ok'){
   const choices=[ea,eb].map((edge,i)=>{
    const v=c.choices[i];if(v.status==='ok')return null;
    const xs=v.candidates.filter(z=>z.selection.edgeId===edge);return xs.length===1?xs[0].selection:undefined;
   });
   if(choices.every(v=>v!==undefined)&&choices.some(Boolean)){
    selected=await T.loadRoute(m,x,y,tile,{selections:choices});
    p.historicalEdgeSelection=[summary(selected),summary(await T.loadRoute(m,y,x,tile,{selections:[...choices].reverse()}))];
   }else p.historicalEdgeSelection='no-exact-eligible-historical-edge-or-selection-not-needed';
  }
  const route=f.status==='ok'?f:selected?.status==='ok'?selected:null;
  if(route){
   p.deltaKm=route.km-km;
   const w=route.ways[Math.floor(route.ways.length/2)],g=w.geometry,j=Math.floor((g.length-1)/2);
   const point={lat:(g[j].lat+g[j+1].lat)/2,lon:(g[j].lon+g[j+1].lon)/2};
   const s=await T.loadSection(m,stations,w,point,tile);
   if(s.status==='ok'){assert(s.km>0&&Number.isFinite(s.km));assert(s.loaded<=48);assert(s.points.length>1);}
   report.sectionSamples.push({pair:[a,b],wayId:w.id,run:w.run,point,status:s.status,km:s.km||null,loaded:s.loaded,individualSegmentFallback:s.status!=='ok'});
  }
 }
 report.automaticDirectionalSuccesses=report.pairs.flatMap(p=>p.automatic||[]).filter(v=>v.status==='ok').length;
 report.historicalSelectedDirectionalSuccesses=report.pairs.flatMap(p=>Array.isArray(p.historicalEdgeSelection)?p.historicalEdgeSelection:[]).filter(v=>v.status==='ok').length;
 // Two directions individually tested, not legal whole-path movement evidence.
 console.log(JSON.stringify(report,null,2));
}
main().catch(e=>{console.error(e);process.exitCode=1;});
