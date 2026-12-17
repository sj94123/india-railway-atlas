'use strict';
// Report-only accounting calls the exact same candidate preflight and loader
// as route/section. No second list of allowable candidate evidence kinds.
const bump=(o,k)=>o[k]=(o[k]||0)+1;
async function associationCoverage(T,m,stations,tile){
 const coverage={resolved:0,unresolved:0,noClaim:0,networkBlocked:0},reasons={};
 for(const s of stations){
  if(T.networkScope(s.tags).blocked){coverage.networkBlocked++;bump(reasons,'network-blocked');continue;}
  const evidence=T.associationEvidence(m,s),row=m.stationAssociationClaims?.stations?.[String(s.id)];
  if(evidence.kind==='none'){coverage.noClaim++;bump(reasons,'no-retained-explicit-claim');continue;}
  if(evidence.ready!==true){
   coverage.unresolved++;bump(reasons,'rejected-claim');bump(reasons,'first:'+evidence.reason);
   for(const reason of row?.reasons||[])bump(reasons,'claim:'+reason);continue;
  }
  const x=await T.loadAnchorChoices(m,s,s,tile),choice=x.choices?.[0];
  if(x.status==='ok'&&choice?.status==='ok'){coverage.resolved++;bump(reasons,'graph-backed-osm-not-official');bump(reasons,'tier:'+evidence.kind);}
  else{coverage.unresolved++;bump(reasons,'pending:'+(choice?.status||x.status));bump(reasons,'first:'+(choice?.reason||x.status));}
 }
 return {coverage,reasons};
}
module.exports={associationCoverage};
