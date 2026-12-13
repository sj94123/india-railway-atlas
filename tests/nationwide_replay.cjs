// Historical nationwide #51 regression. Explicit selections, never station ownership.
// Usage: node tests/nationwide_replay.cjs /path/to/original.zip
// A new snapshot needs a separately reviewed oracle; never auto-update it on failure.
'use strict';
const fs=require('node:fs'),path=require('node:path'),os=require('node:os'),crypto=require('node:crypto'),vm=require('node:vm'),assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const oracle=require('./nationwide_replay_oracle.json');
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
const digest=x=>hash(JSON.stringify(x));
const blob=b=>crypto.createHash('sha1').update('blob '+b.length+'\0').update(b).digest('hex');
const distance=(a,b)=>{const r=Math.PI/180,d=(b[0]-a[0])*r,l=(b[1]-a[1])*r,h=Math.sin(d/2)**2+Math.cos(a[0]*r)*Math.cos(b[0]*r)*Math.sin(l/2)**2;return 12742000*Math.asin(Math.sqrt(Math.min(1,h)));};
function onEdge(p,a,b){
 const c=Math.cos(p[0]*Math.PI/180),dx=(b.lon-a.lon)*c,dy=b.lat-a.lat;
 const t=dx*dx+dy*dy?Math.max(0,Math.min(1,((p[1]-a.lon)*c*dx+(p[0]-a.lat)*dy)/(dx*dx+dy*dy))):0;
 return distance(p,[a.lat+t*dy,a.lon+t*(b.lon-a.lon)])<=.005;
}
function reconcile(r,source){
 assert.equal(r.points.length-1,r.ways.length,'one nonzero geometry step per source way step');
 let length=0;const edges=[];
 for(let i=0;i<r.ways.length;i++){
  const w=r.ways[i],key=String(w.id)+':'+String(w.run),raw=source.get(key);
  assert(raw,'missing original source way '+key);
  assert.equal(digest(w.geometry),digest(raw.geometry),'source geometry changed '+key);
  const a=r.points[i],b=r.points[i+1],g=raw.geometry,matched=[];
  for(let j=1;j<g.length;j++)if(onEdge(a,g[j-1],g[j])&&onEdge(b,g[j-1],g[j]))matched.push(j-1);
  assert.equal(matched.length,1,'geometry step must map uniquely to original edge '+key+' at '+i);
  edges.push(key+':'+matched[0]);length+=distance(a,b);
 }
 assert(Math.abs(length-r.km*1000)<.01,'polyline distance differs from engine');
 return edges;
}
async function main(){
 const zip=process.argv[2];assert(zip,'pass original #51 artifact ZIP');
 assert.equal(hash(fs.readFileSync(zip)),oracle.archiveSha256,'wrong archive; do not silently substitute a new source');
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'atlas-replay-'));
 try{
  // Only unzip the checksum-pinned archive.
  execFileSync('unzip',['-q',zip,'-d',dir]);
  const binding=JSON.parse(fs.readFileSync(path.join(dir,'candidate-binding.json'),'utf8'));
  assert.equal(binding.candidateCommit,oracle.snapshotCommit);
  assert.equal(binding.baselineCommit,oracle.baselineCommit);
  const verified=new Set();
  function read(name){
   const key='snapshot/'+name,meta=binding.files[key];
   assert(meta,'missing binding entry '+key);
   const b=fs.readFileSync(path.join(dir,key));
   if(!verified.has(key)){assert.equal(b.length,meta.bytes,key+' bytes');assert.equal(hash(b),meta.sha256,key+' checksum');verified.add(key);}
   return JSON.parse(b);
  }
  const manifest=read('manifest.json'),stations=read('stations.json');
  assert.equal(binding.files['snapshot/manifest.json'].sha256,oracle.manifestSha256);
  assert.equal(binding.files['snapshot/stations.json'].sha256,oracle.stationsSha256);
  assert.equal(manifest.topologySchemaVersion,2);assert.equal(manifest.fixture,false);
  assert.equal(manifest.inputEvidence.filteredInputSha256,oracle.filteredInputSha256);
  const engine=fs.readFileSync(path.join(__dirname,'../topology.js')),context={window:{}};
  vm.runInNewContext(engine.toString('utf8'),context);
  const T=context.window.AtlasTopology,byCode={};
  for(const [code,id] of Object.entries(oracle.stations)){
   const rows=stations.filter(s=>String(s.id)===id);
   assert.equal(rows.length,1,'exact station ID '+code);assert.equal(rows[0].tags.ref,code);
   byCode[code]=rows[0];
  }
  const report={archiveSha256:oracle.archiveSha256,engineBlob:blob(engine),baselineEngineBlob:oracle.engineBlob,manifestSha256:oracle.manifestSha256,pairs:[]};
  for(const [a,b,edgeA,edgeB,km,tiles,unknownGauge] of oracle.pairs){
   const source=new Map(),cache=new Map(),label=a+'–'+b;
   async function fetchTile(cell){
    assert(manifest.cells.includes(cell),'unexpected tile '+cell);
    if(!cache.has(cell)){
     const rows=read(cell+'.json');
     for(const w of rows){const key=String(w.id)+':'+String(w.run);if(!source.has(key))source.set(key,w);}
     cache.set(cell,rows);
    }
    return cache.get(cell);
   }
   const x=byCode[a],y=byCode[b],choices=await T.loadAnchorChoices(manifest,x,y,fetchTile);
   assert.equal(choices.status,'ok',label+' choices');
   const selections=[edgeA,edgeB].map((edge,i)=>{
    const c=choices.choices[i];if(edge===null){assert.equal(c.status,'ok',label+' ordinary endpoint');return null;}
    assert.equal(c.status,'attachment-ambiguous',label+' explicit endpoint');
    const xs=c.candidates.filter(v=>v.selection.edgeId===edge);assert.equal(xs.length,1,label+' pinned edge '+edge);return xs[0].selection;
   });
   const automatic=await T.loadRoute(manifest,x,y,fetchTile);
   const autoReverse=await T.loadRoute(manifest,y,x,fetchTile);
   for(const v of [automatic,autoReverse]){assert.equal(v.status,'attachment-ambiguous',label+' automatic baseline');assert.equal(v.loaded,8,label+' automatic tile budget');}
   const f=await T.loadRoute(manifest,x,y,fetchTile,{selections}),r=await T.loadRoute(manifest,y,x,fetchTile,{selections:[...selections].reverse()});
   for(const [v,expected] of [[f,[edgeA,edgeB]],[r,[edgeB,edgeA]]]){
    assert.equal(v.status,'ok',label+' selected route');assert(Math.abs(v.km-km)<=.001,label+' distance '+v.km);
    assert(v.loaded<=tiles,label+' tile budget '+v.loaded);assert.equal(v.unknownGauge,unknownGauge,label+' gauge evidence');assert.equal(v.unknownNetwork,true,label+' network evidence');
    assert.deepEqual(Array.from(v.attachments,c=>c.selectedEdgeId||null),expected,label+' endpoint selection');
   }
   assert(Math.abs(f.km-r.km)<1e-8,label+' reverse distance');
   const fe=reconcile(f,source),re=reconcile(r,source);
   assert.deepEqual(fe,[...re].reverse(),label+' reverse edge sequence');
   assert.equal(f.points.length,r.points.length,label+' reverse geometry length');
   for(let i=0;i<f.points.length;i++)assert(distance(f.points[i],r.points[r.points.length-1-i])<.005,label+' reverse geometry');
   // Real-data negative: stale snapshot and cancelled request must fail closed.
   const stale=await T.loadRoute({...manifest,generated:'stale-replay-snapshot'},x,y,fetchTile,{selections});
   assert.equal(stale.status,'selected-anchor-invalid',label+' stale selection');
   assert.equal((await T.loadRoute(manifest,x,y,fetchTile,{selections,active:()=>false})).status,'cancelled');
   report.pairs.push({pair:label,stationIds:[String(x.id),String(y.id)],selected:[edgeA,edgeB],km:f.km,reverseKm:r.km,tiles:[f.loaded,r.loaded],unknownGauge,unknownNetwork:true,steps:fe.length,edgeDigest:digest(fe),reverseEdgeDigest:digest(re),geometryDigest:digest(f.points),reverseGeometryDigest:digest(r.points)});
   console.log(label+' selected both directions; '+f.km.toFixed(3)+' km, '+fe.length+' source edges');
  }
  // A different route on the same source requires explicit review, even if its distance is close.
  assert.equal(Object.keys(oracle.reviewedReport.paths).length,report.pairs.length,'reviewed path coverage');
  for(const p of report.pairs){const expected=oracle.reviewedReport.paths[p.pair];assert(expected,'missing reviewed path '+p.pair);for(const field of ['steps','edgeDigest','reverseEdgeDigest','geometryDigest','reverseGeometryDigest'])assert.equal(p[field],expected[field],p.pair+' '+field+' differs from reviewed #63/#64 path');}
  report.reportSha256=digest(report);
  if(report.engineBlob===oracle.engineBlob)assert.equal(report.reportSha256,oracle.reviewedReport.reportSha256,'same-engine historical report changed');
  console.log(JSON.stringify(report,null,2));
 }finally{fs.rmSync(dir,{recursive:true,force:true});}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
