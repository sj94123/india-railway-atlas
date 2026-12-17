'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs');
const groups={westCentral:[['INDB','DWX'],['DWX','UJN'],['DWX','MKC'],['RTM','NAD'],['BPL','BSL'],['BRC','ST'],['ST','BVI'],['JL','NK']],Delhi:[['NDLS','GZB'],['NDLS','MMCT'],['NZM','CSMT']],eastNortheast:[['HWH','GHY']]};
function evaluate(r){
 const c=r.coverage;
 for(const k of ['resolved','unresolved','noClaim','networkBlocked'])assert(Number.isSafeInteger(c[k])&&c[k]>=0,k);
 assert(Number.isSafeInteger(r.stationDenominator)&&r.stationDenominator>0);
 assert.equal(c.resolved+c.unresolved+c.noClaim+c.networkBlocked,r.stationDenominator);
 const expected=Object.values(groups).flat().map(p=>p.join(':'));
 assert.equal(r.pairs.length,expected.length);
 const pairs=new Map();
 for(const p of r.pairs){
  const k=[p.a,p.b].join(':');
  assert(expected.includes(k)&&!pairs.has(k),'unexpected or duplicate pair');
  assert(!p.automatic||(Array.isArray(p.automatic)&&p.automatic.length===2&&p.automatic.every(x=>typeof x.status==='string')));
  pairs.set(k,p);
 }
 const count=[...pairs.values()].flatMap(p=>p.automatic||[]).filter(x=>x.status==='ok').length;
 assert.equal(r.automaticDirectionalSuccesses,count);
 const complete=(a,b)=>pairs.get([a,b].join(':')).automatic?.every(x=>x.status==='ok')===true;
 const eligible=r.stationDenominator-c.networkBlocked;
 return {eligible,minimumResolvedFraction:0.5,minimumAutomaticDirectionalSuccesses:16,coverageMet:eligible>0&&2*c.resolved>=eligible,directionalMet:count>=16,groups:Object.fromEntries(Object.entries(groups).map(([k,ps])=>[k,ps.some(([a,b])=>complete(a,b))]))};
}
function enforce(r){
 const t=evaluate(r);assert.deepEqual(r.minimumThresholds,t,'inconsistent recorded thresholds');
 assert(t.coverageMet&&t.directionalMet&&Object.values(t.groups).every(Boolean),'nationwide automatic routing minima not met: '+JSON.stringify(t));return t;
}
module.exports={evaluate,enforce,groups};
if(require.main===module){try{console.log(JSON.stringify(enforce(JSON.parse(fs.readFileSync(process.argv[2],'utf8')))));}catch(e){console.error(e.message);process.exitCode=1;}}
