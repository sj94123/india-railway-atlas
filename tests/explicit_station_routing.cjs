'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const topology=new Function('window',fs.readFileSync(path.join(__dirname,'../topology.js'),'utf8')+';return window.AtlasTopology;')({});


const tags={railway:'rail',gauge:'1676',operator:'Indian Railways'};
const point=(n,x,i)=>({nodeId:String(n),lat:22,lon:77+x,vertexIndex:i});
const w={id:10,run:0,tags,geometry:[point(1,0,0),point(2,.002,1),point(3,.004,2),point(4,.006,3)]};
const s=(id,x)=>({id,osm_type:'node',lat:22,lon:77+x,tags:{railway:'station',operator:'Indian Railways',gauge:'1676'}});
const a=s(100,.002),b=s(200,.004),sha='a'.repeat(64),filt='b'.repeat(64);
const claim=(station,n)=>({status:'explicit-claim-pending-incidence',claims:[{reasons:[],stationMembers:[{sourceId:String(station.id),type:'node',role:'station',tags:station.tags}],stopMembers:[{nodeId:String(n),role:'stop',tags:{railway:'stop'},location:[station.lon,station.lat]}]}]});
const raw=(i)=>({wayId:10,nodeIndex:i,previousNode:i,nextNode:i+2,tags:{...tags}});
const manifest={topologySchemaVersion:2,restrictionEvidenceVersion:1,fixture:true,generated:'2026-12-14T00:00:00Z',cells:['22_77'],inputEvidence:{filteredInputSha256:filt},stationAssociationClaims:{schemaVersion:1,sourceSha256:sha,filteredInputSha256:filt,stations:{100:claim(a,2),200:claim(b,3)}},stationRoutingIncidence:{schemaVersion:1,sourceSha256:sha,filteredInputSha256:filt,nodes:{2:[raw(1)],3:[raw(2)]}}};
const copy=x=>JSON.parse(JSON.stringify(x));
const run=m=>topology.route([w],a,b,{manifest:m});
let r=run(manifest);
assert.equal(r.status,'ok');assert.equal(r.attachments[0].mode,'OSM explicit stop-area node (not official)');assert.ok(r.km>.19&&r.km<.22);
for(const mutate of [
 m=>delete m.stationRoutingIncidence,
 m=>delete m.stationAssociationClaims.stations[100],
 m=>m.stationRoutingIncidence.nodes[2][0].tags.gauge='1000',
 m=>m.stationRoutingIncidence.nodes[2][0].tags.railway='construction',
 m=>m.stationRoutingIncidence.nodes[2][0].nextNode=99,
 m=>m.stationAssociationClaims.stations[100].claims[0].stopMembers[0].role='stop_entry_only',
 m=>m.stationAssociationClaims.stations[100].claims[0].stopMembers[0].location=[78,22],
 m=>m.stationRoutingIncidence.nodes[2].push({wayId:99,nodeIndex:0,previousNode:null,nextNode:7,tags:{...tags}}),
 m=>m.stationRoutingIncidence.nodes[2][0].tags.oneway='yes',
 m=>m.stationAssociationClaims.stations[100].claims[0].stopMembers[0].tags.operator='Suburban Railway',
 m=>m.stationAssociationClaims.stations[100].claims[0].stopMembers[0].tags.bridge='yes',
 m=>m.stationAssociationClaims.stations[100].claims[0].stopMembers[0].tags.gauge='invalid',
 m=>m.stationRoutingIncidence.filteredInputSha256='c'.repeat(64)
]){const m=copy(manifest);mutate(m);assert.equal(run(m).status,'attachment-unresolved');}
const no=copy(manifest);delete no.stationAssociationClaims.stations[100];
const legacy=topology.route([w],a,b);assert.equal(legacy.status,'restriction-evidence-unverified');
async function loaders(){
 const fetch=async()=>[w];
 const pass=await topology.loadRoute(manifest,a,b,fetch);assert.equal(pass.status,'ok');
 const tap={lat:22,lon:77.003};
 const section=await topology.loadSection(manifest,[a,b],w,tap,fetch);assert.equal(section.status,'ok');assert.ok(section.attachments.every(x=>x==='OSM explicit stop-area node (not official)'));
 const blocked=await topology.loadSection(no,[a,b],w,tap,fetch);assert.notEqual(blocked.status,'ok');
 const unresolved=await topology.loadRoute(no,a,b,fetch);assert.equal(unresolved.status,'attachment-unresolved');
 const options=await topology.loadAnchorChoices(no,a,b,fetch);assert.equal(options.choices[0].status,'attachment-unresolved');assert.ok(options.choices[0].candidates.length);
 const selected=await topology.loadRoute(no,a,b,fetch,{selections:[options.choices[0].candidates[0].selection,null]});assert.equal(selected.status,'ok');assert.equal(selected.attachments[0].mode,'provisional user-selected track');
}
loaders().then(()=>console.log('Explicit station routing and loader regressions passed')).catch(e=>{console.error(e);process.exitCode=1;});
