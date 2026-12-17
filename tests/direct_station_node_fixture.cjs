'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const T=new Function('window',fs.readFileSync(path.join(__dirname,'../topology.js'),'utf8')+';return window.AtlasTopology;')({});
// Synthetic station code labels are NOT real INDB/DWX source records.
const tags={railway:'rail',gauge:'1676',operator:'Indian Railways'};
const pt=(id,i)=>({nodeId:String(id),lat:22,lon:77+i*.002,vertexIndex:i});
const w={id:10,run:0,tags,geometry:[1,2,3,4].map((id,i)=>pt(id,i))};
const station=(id,code)=>({id,osm_type:'node',lat:22,lon:77+(id-1)*.002,tags:{railway:'station',operator:'Indian Railways',gauge:'1676',ref:code}});
const a=station(2,'FIX-INDB'),b=station(3,'FIX-DWX'),sha='a'.repeat(64),filt='b'.repeat(64);
const raw=i=>({wayId:10,nodeIndex:i,previousNode:i,nextNode:i+2,tags:{...tags}});
const binding=s=>JSON.stringify([String(s.id),s.osm_type,s.lat,s.lon,JSON.stringify(Object.entries(s.tags).sort(([a],[b])=>a.localeCompare(b)))]);
const evidence=s=>{const n={type:'node',id:s.id,version:1,tags:{...s.tags},location:[s.lon,s.lat]};return {rawNode:n,filteredNode:JSON.parse(JSON.stringify(n)),sourceSha256:sha,filteredInputSha256:filt,stationBinding:binding(s),competingStationIdentity:false};};
const m={fixture:true,topologySchemaVersion:2,generated:'synthetic',cells:['22_77'],inputEvidence:{filteredInputSha256:filt},stationAssociationClaims:{schemaVersion:1,sourceSha256:sha,filteredInputSha256:filt,stations:{}},stationRoutingIncidence:{schemaVersion:1,sourceSha256:sha,filteredInputSha256:filt,directStations:{2:evidence(a),3:evidence(b)},nodes:{2:[raw(1)],3:[raw(2)]}}};
const copy=x=>JSON.parse(JSON.stringify(x)),run=(mm=m,rows=[w],x=a,y=b)=>T.route(rows,x,y,{manifest:mm});
assert.equal(T.associationEvidence(m,a).kind,'direct');
const f=run(),r=run(m,[w],b,a);assert.equal(f.status,'ok');assert.equal(r.status,'ok');assert(Math.abs(f.km-r.km)<1e-9);assert(f.attachments.every(x=>x.mode.includes('fixture proof')));
const reordered=copy(m);
for(const d of Object.values(reordered.stationRoutingIncidence.directStations)){
 d.filteredNode={location:d.filteredNode.location,tags:Object.fromEntries(Object.entries(d.filteredNode.tags).reverse()),version:d.filteredNode.version,id:d.filteredNode.id,type:d.filteredNode.type};
}
const reversedTags={...a,tags:Object.fromEntries(Object.entries(a.tags).reverse())};
assert.equal(run(reordered,[w],reversedTags,b).status,'ok','raw/filtered object order is not semantic');
for(const mutate of [
 mm=>mm.stationRoutingIncidence.directStations[2].filteredNode.location.reverse(),
 mm=>mm.stationRoutingIncidence.directStations[2].filteredNode.tags.ref='OTHER',
 mm=>delete mm.stationRoutingIncidence.directStations[2],
 mm=>mm.fixture=false,
 mm=>mm.stationRoutingIncidence.directStations[2].competingStationIdentity=true,
 mm=>mm.stationRoutingIncidence.directStations[2].filteredNode.version=2,
 mm=>mm.stationRoutingIncidence.directStations[2].sourceSha256='c'.repeat(64),
 mm=>mm.stationAssociationClaims.stations[2]={status:'unresolved'},
 mm=>mm.stationRoutingIncidence.nodes[2][0].tags.service='yard',
 mm=>mm.stationRoutingIncidence.nodes[2][0].tags.gauge='1000',
 mm=>mm.stationRoutingIncidence.nodes[2][0].tags.oneway='yes',
 mm=>mm.stationRoutingIncidence.nodes[2][0].nextNode=99,
 mm=>mm.stationRoutingIncidence.nodes[2].push({wayId:11,nodeIndex:0,previousNode:null,nextNode:99,tags:{...tags}}),
 mm=>{for(const n of ['rawNode','filteredNode'])mm.stationRoutingIncidence.directStations[2][n].tags.access='private';}
]){const mm=copy(m);mutate(mm);assert.equal(run(mm).status,'attachment-unresolved');}
const branch={id:11,run:0,tags:{...tags},geometry:[{...w.geometry[1],vertexIndex:0},{nodeId:'9',lat:22.001,lon:77.002,vertexIndex:1}]};
assert.equal(run(m,[w,branch]).status,'attachment-unresolved','shared crossing/junction cannot be guessed');
const parallel={id:12,run:0,tags:{...tags},geometry:w.geometry.map((p,i)=>({...p,nodeId:String(20+i),lat:p.lat+.0001}))};
assert.equal(run(m,[w,parallel]).status,'ok','independent parallel track does not replace exact typed node');
assert.equal(run(m,[parallel]).status,'attachment-unresolved','no nearest-only projection');
async function main(){
 const {associationCoverage}=require('./association_coverage.cjs');
 let loads=0;const fetch=async()=>{loads++;return [w];};
 const x=await T.loadAnchorChoices(m,a,a,fetch);assert.equal(x.status,'ok');assert.equal(x.choices[0].status,'ok');
 assert.equal((await T.loadRoute(m,a,b,fetch)).status,'ok');
 const report=await associationCoverage(T,m,[a,b],fetch);
 assert.equal(report.coverage.resolved,2);assert.equal(report.reasons['tier:direct'],2);assert.equal(report.coverage.noClaim,0);
 const n=copy(m);delete n.stationRoutingIncidence.directStations[2];
 const y=await T.loadAnchorChoices(n,a,a,fetch);assert.equal(y.choices[0].reason,'missing-evidence');
 loads=0;const missing=await associationCoverage(T,n,[a],fetch);assert.equal(missing.coverage.noClaim,1);assert.equal(loads,0);
 const rejected=copy(m);rejected.stationAssociationClaims.stations[2]={status:'unresolved'};
 const rejectReport=await associationCoverage(T,rejected,[a],fetch);assert.equal(rejectReport.coverage.unresolved,1);assert.equal(loads,0);
 const wrong=copy(m);wrong.stationRoutingIncidence.nodes[2][0].nextNode=99;
 const wrongReport=await associationCoverage(T,wrong,[a],fetch);assert.equal(wrongReport.reasons['first:raw-graph-incidence-mismatch'],1);assert.equal(wrongReport.coverage.unresolved,1);
}
main().then(()=>console.log('Exact typed node review prototype fixtures passed; no real-world evidence')).catch(e=>{console.error(e);process.exitCode=1;});
