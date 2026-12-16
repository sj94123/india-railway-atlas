'use strict';
// The exact fresh UI observer, but with synthetic explicit-stop fixtures only.
const assert=require('node:assert/strict');
const {observe}=require('./fresh_snapshot_browser.cjs');
const {bindFixture}=require('./fixture_binding.cjs');
const tags={railway:'rail',gauge:'1676',operator:'Indian Railways'};
const point=(n,x,i)=>({nodeId:String(n),lat:22,lon:77+x,vertexIndex:i});
const w={id:10,run:0,type:'way',tags,geometry:[point(1,0,0),point(2,.002,1),point(3,.004,2),point(4,.006,3)]};
const station=(id,x,ref,name)=>({id,osm_type:'node',lat:22,lon:77+x,tags:{railway:'station',operator:'Indian Railways',gauge:'1676',ref,name}});
const a=station(100,.002,'FIXA','Fixture Alpha'),b=station(200,.004,'FIXB','Fixture Beta'),c=station(300,.005,'FIXC','Fixture Gamma');
const sha='a'.repeat(64),filt='b'.repeat(64);
const claim=(s,n)=>({status:'explicit-claim-pending-incidence',claims:[{reasons:[],stationMembers:[{sourceId:String(s.id),type:'node',role:'station',tags:s.tags}],stopMembers:[{nodeId:String(n),role:'stop',tags:{railway:'stop'},location:[s.lon,s.lat]}]}]});
const raw=i=>({wayId:10,nodeIndex:i,previousNode:i,nextNode:i+2,tags:{...tags}});
const manifest={topologySchemaVersion:2,fixture:true,prototype:true,generated:'2026-12-14T00:00:00Z',stations:3,cells:['22_77'],inputEvidence:{filteredInputSha256:filt},stationAssociationClaims:{schemaVersion:1,sourceSha256:sha,filteredInputSha256:filt,stationCount:3,stations:{100:claim(a,2),200:claim(b,3)}},stationRoutingIncidence:{schemaVersion:1,sourceSha256:sha,filteredInputSha256:filt,nodes:{2:[raw(1)],3:[raw(2)]}}};
const resources={'stations.json':[a,b,c],'overview.json':[{...w,geometry:w.geometry.map(p=>[p.lat,p.lon])}],'22_77.json':[w]};
const fixture={'manifest.json':bindFixture(manifest,resources),...resources};
const report={candidateCommit:'fixture',bindingSha256:sha,stationDenominator:3,pairs:[
 {a:'FIXA',b:'FIXB',stationIds:['100','200'],automatic:[{status:'ok'}]},
 {a:'FIXA',b:'FIXC',stationIds:['100','300'],automatic:[{status:'attachment-unresolved'}]}
]};
(async()=>{
 const out=await observe(Buffer.from(JSON.stringify(report)),fixture);
 assert.equal(out.cases.length,4);for(const row of out.cases)assert.equal(row.status,'observed-pass',JSON.stringify(row));
 const missing=await observe(Buffer.from(JSON.stringify({...report,pairs:[]})),fixture);
 assert.equal(missing.cases.length,4);assert(missing.cases.every(x=>x.status==='missing-sample'));
 console.log('PASS exact fresh UI observer on synthetic positive and unresolved station cases; missing samples remain explicit');
})().catch(e=>{console.error(e);process.exitCode=1;});
