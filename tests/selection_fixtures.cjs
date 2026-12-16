'use strict';
// All stations, incidences and resources in these cases are synthetic.
const assert=require('node:assert/strict');
const {bindFixture,explicitClaims}=require('./fixture_binding.cjs');
function selectionFixture(localRows,ss,remote='none',attachments=[]){
 assert.ok(['none','missing','pending'].includes(remote));
 const resources={'stations.json':ss,'overview.json':localRows.map(w=>({...w,geometry:w.geometry.map(q=>[q.lat,q.lon])})),'22_75.json':localRows};
 const cells=['22_75'];
 // Empty is the expected content if the simulated request succeeds; 503 is never a valid resource.
 if(remote!=='none'){cells.push('22_76');resources['22_76.json']=[];}
 const marker={topologySchemaVersion:2,fixture:true,prototype:true,generated:'2026-01-01',stations:ss.length,cells,inputEvidence:{filteredInputSha256:'b'.repeat(64)}};
 const manifest=bindFixture(explicitClaims(marker,localRows,attachments),resources);
 return {manifest,resources};
}
function sectionFixture(localRows,ss,remote){
 // The calling tests explicitly identify their synthetic stop IDs; no coordinate matching.
 const attachments=ss.flatMap(s=>s.osm_type==='node'&&String(s.id)==='101'?[[s,'101']]:s.osm_type==='node'&&String(s.id)==='104'?[[s,'104']]:[]);
 return selectionFixture(localRows,ss,remote,attachments);
}
async function observeRemote(started,timeout=10000){
 let timer;try{await Promise.race([started,new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('Expected selection to request remote fixture tile before cancellation')),timeout);})]);}finally{clearTimeout(timer);}
}
module.exports={selectionFixture,sectionFixture,observeRemote};
