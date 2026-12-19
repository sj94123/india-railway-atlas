'use strict';
// Actual committed Dec 11 data; no synthetic station or way substitution. Run: node tests/actual_legacy_data.cjs
// Algorithm and bounded UI-branch check only; Leaflet distance and DOM shims, not browser acceptance.
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..');
const expected={
  "data/manifest.json": "f8c8abbd2b648331ba376fc1473bf80074a1f5e9",
  "data/stations.json": "b42699e294461b6968a5e8e6bc95fa78f7aa5179",
  "data/22_75.json": "942f28300989aa35c2c36ad4b5787ddc5a038d41",
  "data/22_76.json": "acd097d83363ca5ed058cac46d8f03c75c7c7279",
  "data/23_75.json": "0c39cff8c8197a97e4a1ac1c5dadcbf1519a5717",
  "data/23_76.json": "16430472b2fad94ef87611b76fc6b961ccb0d614"
};
const read=p=>fs.readFileSync(path.join(root,p));
const data={};for(const [p,want] of Object.entries(expected)){const b=read(p);const got=crypto.createHash('sha1').update('blob '+b.length+'\0').update(b).digest('hex');assert.equal(got,want,'fixture identity '+p+'; explicitly review new data before updating');data[p]=JSON.parse(b);}
async function actualDataChecks(html,topology,d,check) {
 const cut=(a,b)=>{const i=html.indexOf(a),j=html.indexOf(b,i);check(i>=0&&j>i,'source boundaries '+a);return html.slice(i,j);};
 const window={};new Function('window',topology)(window);
 const AtlasTopology=window.AtlasTopology;
 const manifest=d['data/manifest.json'],staticStations=d['data/stations.json'];
 const L={latLng:(lat,lon)=>({distanceTo:([y,x])=>{const rad=Math.PI/180,a=Math.sin((y-lat)*rad/2)**2+Math.cos(lat*rad)*Math.cos(y*rad)*Math.sin((x-lon)*rad/2)**2;return 12742000*Math.asin(Math.sqrt(Math.min(1,a)));}})};
 const api=new Function('AtlasTopology','L','staticStations',cut('const stationIdentityCache=','const supplementalStations=')+cut('function railwayPath(','function gradeWarning(')+'return {stationSearch,stationIdentity,stationRoutingEligible,railwayPath};')(AtlasTopology,L,staticStations);
 check(manifest.generated==='2026-12-11T12:18:44.562779+00:00'&&manifest.cells.length===308&&staticStations.length===10603,'legacy snapshot identity');
 const exact=q=>api.stationSearch(q,true), id=(q,n)=>{const s=exact(q).find(s=>String(s.id)===n);check(!!s,q+' '+n);return s;};
 const a=id('INDB','560706957'),b=id('DWX','664210317'),c=id('UJN','664194936'),kkd=exact('KKD');
 check(exact('INDB').length===1&&exact('DWX').length===1&&exact('UJN').length===1,'local identity');
 const ndls=exact('NDLS'),ptp=exact('PTP');
 check(ndls.length===2&&ndls.filter(api.stationRoutingEligible).length===1,'NDLS ambiguous metro and IR');
 check(ptp.length===3&&ptp.filter(api.stationRoutingEligible).length===2,'PTP ambiguous eligible records');
 const keys=(a,b)=>manifest.cells.filter(k=>{const [y,x]=k.split('_').map(Number);return y>=Math.floor(Math.min(a.lat,b.lat)-.35)&&y<=Math.floor(Math.max(a.lat,b.lat)+.35)&&x>=Math.floor(Math.min(a.lon,b.lon)-.35)&&x<=Math.floor(Math.max(a.lon,b.lon)+.35)});
 const local=keys(a,b);
 check(local.length===4&&local.every(k=>d['data/'+k+'.json']),'exact loaded local cells');
 const ways=[...new Map(local.flatMap(k=>d['data/'+k+'.json']).map(w=>[w.id,w])).values()];
 check(ways.length===664,'deduplicated mapped ways');
 const distances=[];
 for(const [p,q,want] of [[a,b,38.865690],[b,c,40.386342],[a,c,62.450920]]){
  const r=api.railwayPath(ways,p,q),reverse=api.railwayPath(ways,q,p);
  check(r&&reverse&&Math.abs(r.km-want)<.002&&Math.abs(r.km-reverse.km)<1e-7,'provisional route distance/reversal '+p.id+' '+q.id);
  check(r.points.length>2&&r.ways.length>0,'mapped geometry, not a straight-line fallback');
  distances.push(r.km);
 }
 check(kkd.length===1&&api.railwayPath(ways,a,kkd[0])===null,'no path in loaded local graph, not nationwide absence');
 for(const s of ptp.filter(api.stationRoutingEligible))check(api.railwayPath(ways,a,s)===null,'no path to eligible PTP record in loaded graph');
 const csmt=exact('CSMT').find(api.stationRoutingEligible),nd=ndls.find(api.stationRoutingEligible);
 check(csmt&&keys(nd,csmt).length===66,'actual long route exceeds 48-tile bound');
 let fetches=0;
 const strict=await AtlasTopology.loadRoute(manifest,a,b,()=>{fetches++;throw Error('unexpected legacy fallback')});
 check(strict.status==='restriction-evidence-unverified'&&fetches===0,'strict v2 must abstain on legacy data');
 // Invoke the actual UI long-route function in a minimal DOM shim; no tile requests or drawing allowed.
 const routeStatus={textContent:''};let called=0;
 const route=new Function('manifest','stationRoutingEligible','stationIdentity','stationName','$','routeLayer','beginRailSelection','staticJSON','let routeVersion=0;'+cut('async function selectRoute(','$(\'routeForm\').onsubmit=')+'return selectRoute;')(manifest,api.stationRoutingEligible,api.stationIdentity,s=>String(s.id),()=>routeStatus,{clearLayers(){}},()=>{},()=>{called++;throw Error('unexpected long route fetch')});
 await route(nd,csmt);
 check(called===0&&/search incomplete.*48-tile/.test(routeStatus.textContent),'UI explicit incomplete, no long-route fetch');
 return {local,distances,ways:ways.length,strict:strict.status,longTiles:keys(nd,csmt).length};
}
actualDataChecks(read('index.html').toString(),read('topology.js').toString(),data,(v,msg)=>assert.ok(v,msg)).then(r=>console.log('ACTUAL_LEGACY_DATA_PASS',JSON.stringify(r))).catch(e=>{console.error(e);process.exitCode=1;});
