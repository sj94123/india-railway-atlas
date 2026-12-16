'use strict';
// Only used by synthetic test fixtures. Never attach a real station by proximity.
const {createHash}=require('node:crypto');
const assert=require('node:assert/strict');
const sha=bytes=>createHash('sha256').update(bytes).digest('hex');
function bindFixture(manifest,resources){
 assert.equal(manifest.fixture,true,'only synthetic fixture resource binding');
 const names=['stations.json','overview.json',...manifest.cells.map(k=>k+'.json')].sort();
 assert.equal(new Set(names).size,names.length);
 assert.deepEqual(Object.keys(resources).sort(),names);
 const hashes=Object.fromEntries(names.map(name=>[name,sha(JSON.stringify(resources[name]))]));
 return {...manifest,restrictionEvidenceVersion:1,restrictionResourceHashes:hashes,restrictionResourceSetSha256:sha(JSON.stringify(hashes))};
}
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
module.exports={bindFixture,explicitClaims,sha};
