// Synthetic endpoints specified by node ID, no distance-derived claims. Keep independent original graph checks.
const assert=require('node:assert/strict');
const {bindFixture,explicitClaims}=require('./fixture_binding.cjs');
const pt=(id,lat,lon,vertexIndex)=>({nodeId:String(id),lat,lon,vertexIndex});
const way=(id,points,tags={},run=0)=>({id,run,type:'way',tags:{railway:'rail',gauge:'1676',...tags},geometry:points.map((p,i)=>pt(...p,run+i))});
const a=[101,22.70,75.85],b=[102,22.70,75.86],c=[103,22.71,75.86],d=[104,22.71,75.88];
const station=(p,ref)=>({id:p[0],osm_type:'node',lat:p[1],lon:p[2],tags:{railway:'station',network:'IR',name:ref,'railway:ref':ref}});
const stations=[station(a,'G'),station(d,'JBP')];
const main=[way(10,[a,b],{network:'IR'}),way(11,[b,c],{service:'crossover'}),way(12,[c,d],{network:'IR'})];
const lifecycleRows=[way(31,[[301,22.705,75.85],[302,22.705,75.86]],{disused:'yes',tracks:'2'}),way(32,[[303,22.706,75.85],[304,22.706,75.86]],{construction:'rail',tracks:'3'}),way(33,[[305,22.707,75.85],[306,22.707,75.86]],{proposed:'rail',tracks:'2'})];
const rows=[...main,...lifecycleRows];
const manifest0={topologySchemaVersion:2,fixture:true,prototype:true,generated:'2026-01-01',stations:2,cells:['22_75'],inputEvidence:{filteredInputSha256:'b'.repeat(64)}};
const resources={'stations.json':stations,'overview.json':rows.map(w=>({...w,geometry:w.geometry.map(q=>[q.lat,q.lon])})),'22_75.json':rows};
const manifest=bindFixture(explicitClaims(manifest0,rows,[[stations[0],'101'],[stations[1],'104']]),resources);
// Literal expected stop incidence independently checked, not asserted by the production graph.
assert.deepEqual(manifest.stationRoutingIncidence.nodes,{'101':[{wayId:10,nodeIndex:0,previousNode:null,nextNode:'102',tags:{railway:'rail',gauge:'1676',network:'IR'}}],'104':[{wayId:12,nodeIndex:1,previousNode:'103',nextNode:null,tags:{railway:'rail',gauge:'1676',network:'IR'}}]});
// This small fixture helper for in-memory cases (not network-bound browser resources).
// Endpoints may use deliberately modified fixture gauge / raw incidences, but no proximity inference.
function graphManifest(rows,ss=stations){
 return explicitClaims(manifest,rows,ss.flatMap(s=>String(s.id)==='101'?[[s,'101']]:String(s.id)==='104'?[[s,'104']]:[]));
}
module.exports={a,b,c,d,stations,main,rows,lifecycleRows,resources,manifest,graphManifest,way};
