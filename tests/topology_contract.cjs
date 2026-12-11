// Reference contract only: not imported by the deployed browser or extractor.
// V2 geometry uses {lat,lon,nodeId:"<OSM decimal ID>"}; split missing vertices
// into separate runs with stable way/run identity. Never infer ID from coordinates.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {performance} = require('node:perf_hooks');

function eligible(tags={}) {
  const lifecycle = ['construction','proposed','construction:railway','proposed:railway','disused:railway','abandoned:railway'];
  return ['rail','narrow_gauge'].includes(tags.railway) &&
    !lifecycle.some(k=>tags[k] && tags[k]!=='no') &&
    (!tags.service || tags.service==='crossover');
}
function gauges(value) {
  if (typeof value !== 'string' || !/^\d+(?:\s*;\s*\d+)*$/.test(value.trim())) return [];
  return [...new Set(value.trim().split(/\s*;\s*/).map(Number).filter(n=>n>0))].sort((a,b)=>a-b);
}
function valid(p) {
  return p && typeof p.nodeId==='string' && /^[1-9]\d*$/.test(p.nodeId) &&
    Number.isFinite(p.lat) && Math.abs(p.lat)<=90 && Number.isFinite(p.lon) && Math.abs(p.lon)<=180;
}
function runs(vertices) {
  const out=[]; let run=[];
  for (const p of vertices) {
    if (valid(p)) run.push(p);
    else {if(run.length>=2)out.push(run);run=[];}
  }
  if(run.length>=2)out.push(run);
  return out;
}
function build(ways) {
  const adj=new Map(), positions=new Map(), seen=new Map(), edgeIds=new Set();
  function link(from,to,edge) {
    if(!adj.has(from))adj.set(from,[]);
    adj.get(from).push({...edge,to});
  }
  for (const w of ways) {
    const key=String(w.id)+':'+String(w.run??0);
    const fingerprint=JSON.stringify([w.tags,w.geometry]);
    if(seen.has(key)) {
      if(seen.get(key)!==fingerprint) throw Error('Conflicting duplicate way run: '+key);
      continue;
    }
    seen.set(key,fingerprint);
    if(!eligible(w.tags))continue;
    for(const [r,pts] of runs(w.geometry||[]).entries()) {
      for(const p of pts) {
        const xy=JSON.stringify([p.lat,p.lon]);
        if(positions.has(p.nodeId)&&positions.get(p.nodeId)!==xy)throw Error('Conflicting node coordinates: '+p.nodeId);
        positions.set(p.nodeId,xy);
      }
      for(let i=1;i<pts.length;i++){
        const a=pts[i-1],b=pts[i];if(a.nodeId===b.nodeId)continue;
        const id=key+':'+r+':'+(i-1);
        const edge={id,gauges:gauges(w.tags.gauge),distance:Math.hypot(a.lat-b.lat,a.lon-b.lon)};
        edgeIds.add(id);link(a.nodeId,b.nodeId,edge);link(b.nodeId,a.nodeId,edge);
      }
    }
  }
  return {adj,edgeIds};
}
// A route state carries one continuous explicit gauge; unknown edges cannot
// reset it to a different known gauge. Unknown evidence is flagged. The
// optional required edge is used to test section connectivity through a tap.
function trace(graph,start,end,required=null) {
  const queue=[{node:start,gauge:null,passed:false,unknown:false,distance:0,path:[]}],best=new Map();
  while(queue.length){
    queue.sort((a,b)=>b.distance-a.distance);
    const s=queue.pop(),key=JSON.stringify([s.node,s.gauge,s.passed,s.unknown]);
    if(best.has(key)&&best.get(key)<=s.distance)continue;
    best.set(key,s.distance);
    if(s.node===end&&(!required||s.passed))return s;
    for(const e of graph.adj.get(s.node)||[]){
      if(s.path.includes(e.id))continue; // reference simple edge walk, not production Dijkstra
      const choices=e.gauges.length?(s.gauge===null?e.gauges:e.gauges.filter(g=>g===s.gauge)):[s.gauge];
      for(const gauge of choices)queue.push({node:e.to,gauge,passed:s.passed||e.id===required,unknown:s.unknown||!e.gauges.length,distance:s.distance+e.distance,path:[...s.path,e.id]});
    }
  }
  return null;
}
const p=(id,x,y=0)=>({nodeId:String(id),lat:y,lon:x});
const w=(id,geometry,tags={},run=0)=>({id,run,geometry,tags:{railway:'rail',gauge:'1676',...tags}});
const a=p(1,0),b=p(2,1),c=p(3,2),d=p(4,1,1),coincident=p(5,1);
function both(ways,from,to,edge,expected){
  const graph=build(ways);
  assert.equal(Boolean(trace(graph,from,to)),expected,'full route');
  assert.equal(Boolean(trace(graph,from,to,edge)),expected,'section through selected edge');
}
both([w(10,[a,b]),w(11,[coincident,d])],'1','4','10:0:0:0',false);
both([w(10,[a,b]),w(11,[b,d])],'1','4','10:0:0:0',true);
both([w(10,[a,null,c])],'1','3','10:0:0:0',false);
assert.equal(runs([a,b,null,c,d]).length,2);
both([w(10,[a,b]),w(11,[b,c],{gauge:'1000'})],'1','3','10:0:0:0',false);
both([w(10,[a,b]),w(11,[b,c],{gauge:'1000;1676'})],'1','3','10:0:0:0',true);
both([w(10,[a,b]),w(11,[b,c],{service:'crossover'})],'1','3','11:0:0:0',true);
for(const tags of [{service:'yard'},{service:'siding'},{service:'spur'},{construction:'rail'},{'proposed:railway':'rail'},{'disused:railway':'rail'},{railway:'construction'}])
  both([w(10,[a,b]),w(11,[b,c],tags)],'1','3','10:0:0:0',false);
const e=p(6,3),unknown=w(11,[b,c],{gauge:undefined});
both([w(10,[a,b]),unknown,w(12,[c,e],{gauge:'1000'})],'1','6','10:0:0:0',false);
assert.equal(trace(build([w(10,[a,b]),unknown]),'1','3').unknown,true);
assert.equal(build([w(10,[a,b]),w(10,[a,b])]).edgeIds.size,1);
assert.throws(()=>build([w(10,[a,b]),w(10,[a,c])]),/Conflicting duplicate/);
assert.throws(()=>build([w(10,[a,b]),w(11,[p(2,1.1),c])]),/Conflicting node/);
const detour=trace(build([w(10,[a,b]),w(11,[b,d]),w(12,[d,c])]),'1','3');
assert.ok(detour.distance>2);assert.equal(detour.path.length,3);
assert.equal(build([w(10,[{lat:0,lon:0},{lat:0,lon:1}])]).edgeIds.size,0);
console.log('Reference topology adversarial fixtures PASS (not deployed graph acceptance)');
// Baseline/encoding overhead estimate on one real committed tile only. Dummy IDs
// are synthetic, used exclusively for byte-size measurement, never persisted.
const dir=path.join(__dirname,'..','data');
const manifest=JSON.parse(fs.readFileSync(path.join(dir,'manifest.json'),'utf8'));
const files=manifest.cells.map(k=>path.join(dir,k+'.json'));
const sizes=files.map(file=>({file,bytes:fs.statSync(file).size})).sort((a,b)=>b.bytes-a.bytes);
const chosen=sizes[0], raw=fs.readFileSync(chosen.file,'utf8');
const t=performance.now(), ways=JSON.parse(raw), parseMs=performance.now()-t;
let n=0; const synthetic=ways.map(way=>({...way,geometry:(way.geometry||[]).map(pt=>({...pt,nodeId:String(10000000000+n++)}))}));
const v2=Buffer.byteLength(JSON.stringify(synthetic)), base=Buffer.byteLength(raw);
console.log(JSON.stringify({measurement:'largest legacy tile; synthetic ID encoding estimate only',tile:path.basename(chosen.file),tiles:files.length,totalLegacyTileBytes:sizes.reduce((s,x)=>s+x.bytes,0),largestTileBytes:base,vertices:n,estimatedV2TileBytes:v2,estimatedIncreasePercent:(v2/base-1)*100,legacyParseMs:parseMs,nodeHeapUsedBytes:process.memoryUsage().heapUsed}));
