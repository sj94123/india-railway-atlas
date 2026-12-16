/* Node-ID routing for isolated schema-v2 snapshots. No coordinate-derived topology. */
'use strict';
window.AtlasTopology=(()=>{
const key=w=>String(w.id)+':'+String(w.run);
const valid=p=>p&&typeof p.nodeId==='string'&&/^[1-9]\d*$/.test(p.nodeId)&&Number.isFinite(p.lat)&&Math.abs(p.lat)<=90&&Number.isFinite(p.lon)&&Math.abs(p.lon)<=180;
const positive=v=>v&&v!=='no';
 const zones=new Set('nr wr sr scr ecr nwr nfr er cr ner swr ncr ser wcr ecor secr kr ir'.split(' '));
 const irNames=new Set(['indian railway','indian railways','konkan railway',...['northern','western','southern','eastern','central','north central','north eastern','north western','northeast frontier','south central','south eastern','south western','south east central','west central','east coast','east central'].flatMap(d=>[d+' railway',d+' railways'])]);
function networkScope(t){
 t=t||{};
 const norm=v=>String(v||'').trim().toLowerCase().replace(/\s+/g,' '),labels=new Set();
 for(const val of [norm(t.network),norm(t.operator)]){
  if((/\b(?:pakistan|bangladesh|nepal|sri lanka)\b/.test(val)&&/rail|ministry/.test(val))||val.includes('বাংলাদেশ রেল'))labels.add('cross_border_network');
  else if(val.includes('suburban'))labels.add('suburban');
  else if(val.includes('metro')||['gmrc','mahametro','pmrda'].includes(val))labels.add('metro');
  else if(zones.has(val)||irNames.has(val))labels.add('ir');
  else if(['rapidx','namo bharat','national capital region transport corporation','dfccil','bhakra railways','bhakra beas management board (bbmb)'].includes(val))labels.add('other');
 }
 const mode=norm(t.station);
 if(['subway','metro'].includes(mode))labels.add('metro');
 else if(['light_rail','monorail'].includes(mode))labels.add('other');
 const scopes=[...labels],conflict=scopes.length>1&&!(labels.size===2&&labels.has('ir')&&labels.has('suburban'));
 const scope=conflict?'unknown':labels.has('suburban')?'suburban':scopes[0]||'unknown';
 const blocked=conflict||['metro','other','cross_border_network'].includes(scope);
 return {scope,conflict,blocked};
}
// Lifecycle classification uses only delivered source tags; does not establish official status.
function lifecycle(t){
 t=t||{};
 const norm=v=>String(v??'').trim().toLowerCase();
 const rail=['rail','narrow_gauge'],states=['construction','proposed','disused','abandoned'];
 const kind=norm(t.railway),claims=new Set(),types=new Set();
 if(rail.includes(kind))types.add(kind);
 else if(states.includes(kind))claims.add(kind);
 else if(kind)return 'unknown';
 for(const state of states){
  for(const field of [state,state+':railway']){
   const v=norm(t[field]);
   if(!v)continue;
   if(['no','false','0'].includes(v)){
    if(kind===state||[state,state+':railway'].some(k=>['yes','true','1',...rail].includes(norm(t[k]))))return 'unknown';
    continue;
   }
   if(!['yes','true','1',...rail].includes(v))return 'unknown';
   claims.add(state);
   if(rail.includes(v))types.add(v);
  }
 }
 if(types.size!==1||claims.size>1)return 'unknown';
 return claims.size?[...claims][0]:'operational';
}
const eligible=t=>!networkScope(t).blocked&&lifecycle(t)==='operational'&&(!t.service||t.service==='crossover');
// Map topology only: absence is unknown, not operational permission.
const restrictionKey=k=>/^(?:access|oneway|direction|train|rail|railway:(?:access|direction|preferred_direction|bidirectional|oneway)|vehicle|motor_vehicle|foot|bicycle|horse|motorcar|motorcycle|bus|psv|hgv|goods|taxi|tram|light_rail|subway|freight|passenger)(?::|$)/.test(k)||/(?:^|:)(?:conditional|forward|backward)$/.test(k);
const restrictionTags=t=>Object.fromEntries(Object.entries(t||{}).filter(([k])=>restrictionKey(k)));
const restrictions=t=>{
 const r=restrictionTags(t),has=k=>Object.hasOwn(r,k),blocked=()=>({forward:false,reverse:false,unknownAccess:true,unknownDirection:true});
 // Only understood generic tags and railway preference/regular bidirectionality.
 // Unsupported mode-specific/directional/conditional restrictions abstain, even if apparently permissive.
 const supported=new Set(['access','oneway','railway:preferred_direction','railway:bidirectional']);
 // The raw evidence projection is deliberately broader than train traversal restrictions.
 const applicable=k=>/^(?:access|oneway|direction|train|rail|railway:(?:access|direction|preferred_direction|bidirectional|oneway)|vehicle|freight|passenger)(?::|$)/.test(k);
 if(Object.keys(r).some(k=>applicable(k)&&!supported.has(k)))return blocked();
 if(has('access')&&!['yes','permissive'].includes(r.access))return blocked();
 if(has('oneway')&&!['yes','no','-1'].includes(r.oneway))return blocked();
 if(has('railway:preferred_direction')&&!['forward','backward','both'].includes(r['railway:preferred_direction']))return blocked();
 if(has('railway:bidirectional')&&(r['railway:bidirectional']!=='regular'||['yes','-1'].includes(r.oneway)))return blocked();
 return {forward:r.oneway!=='-1',reverse:r.oneway!=='yes',unknownAccess:!has('access'),unknownDirection:!has('oneway')&&!has('railway:bidirectional')};
};
const traversable=t=>{const r=restrictions(t);return r.forward||r.reverse;};
const gauges=v=>typeof v==='string'&&/^[1-9]\d*(?:\s*;\s*[1-9]\d*)*$/.test(v.trim())?[...new Set(v.trim().split(/\s*;\s*/))]:[];
const metres=(a,b)=>{const rad=Math.PI/180,d=(b.lat-a.lat)*rad,l=(b.lon-a.lon)*rad,h=Math.sin(d/2)**2+Math.cos(a.lat*rad)*Math.cos(b.lat*rad)*Math.sin(l/2)**2;return 12742000*Math.asin(Math.sqrt(Math.min(1,h)));};
const tagsKey=t=>JSON.stringify(Object.entries(t||{}).sort(([a],[b])=>a.localeCompare(b)));
function unique(rows){
 const seen=new Map();
 for(const w of rows){
  if(!Number.isSafeInteger(w.id)||w.id<=0||!Number.isSafeInteger(w.run)||w.run<0||!Array.isArray(w.geometry)||w.geometry.length<2||!w.geometry.every((p,i)=>valid(p)&&p.vertexIndex===w.run+i))throw Error('Invalid or mixed topology tile');
  const k=key(w),fingerprint=JSON.stringify([tagsKey(w.tags),w.geometry.map(p=>[p.nodeId,p.lat,p.lon,p.vertexIndex])]);
  if(seen.has(k)){if(seen.get(k).fingerprint!==fingerprint)throw Error('Conflicting run copies '+k);continue;}
  seen.set(k,{w,fingerprint});
 }
 return [...seen.values()].map(x=>x.w);
}
function build(rows){
 const nodes=new Map(),adj=new Map(),reverseAdj=new Map(),segments=[],grade=new Map(),badWays=new Set(),badNodes=new Set(),badEdges=[],gradeTransitions=new Set();
 const operational=[];
 const link=(u,e)=>{if(!adj.has(u))adj.set(u,[]);adj.get(u).push(e);};
 for(const w of unique(rows)){
  const g=w.geometry,t=w.tags||{};
  for(const p of g){
   const old=nodes.get(p.nodeId);
   if(old&&(old.lat!==p.lat||old.lon!==p.lon))throw Error('Conflicting coordinates at node '+p.nodeId);
   nodes.set(p.nodeId,p);
  }
  if(!eligible(t))continue;
  operational.push(w);
  const bridge=positive(t.bridge),tunnel=positive(t.tunnel);
  if(bridge&&tunnel){badWays.add(key(w));continue;}
  const kind=bridge?'bridge':tunnel?'tunnel':null;
  if(!kind)continue;
  for(const p of g){
   const old=grade.get(p.nodeId);
   if(old&&(old.kind!==kind||(old.layer&&t.layer&&old.layer!==t.layer)))badNodes.add(p.nodeId);
   if(!old)grade.set(p.nodeId,{kind,layer:t.layer});
   else if(!old.layer&&t.layer)old.layer=t.layer;
  }
 }
 // Exact shared terminal vertex, two distinct ways, two incidences, compatible
 // gauge: sequential grade change rather than a conflicting interior crossing.
 // Count every operational way (even ungraded or contradictory) at the node.
 if(badNodes.size){
  const incidents=new Map();
  for(const w of operational)for(const [i,p] of w.geometry.entries()){
   if(!badNodes.has(p.nodeId))continue;
   if(!incidents.has(p.nodeId))incidents.set(p.nodeId,[]);
   incidents.get(p.nodeId).push({w,terminal:i===0||i===w.geometry.length-1});
  }
  for(const n of badNodes){
   const xs=incidents.get(n)||[];
   if(xs.length!==2||!xs.every(x=>x.terminal&&!badWays.has(key(x.w)))||xs[0].w.id===xs[1].w.id)continue;
   const a=gauges(xs[0].w.tags.gauge),b=gauges(xs[1].w.tags.gauge);
   if(a.length&&b.length&&!a.some(g=>b.includes(g)))continue;
   badNodes.delete(n);gradeTransitions.add(n);
  }
 }
 for(const w of operational){
  const g=w.geometry,t=w.tags||{};
  for(let i=1;i<g.length;i++){
   const p=g[i-1],q=g[i],u=p.nodeId,v=q.nodeId;if(u===v)continue;
   const id=key(w)+':'+(i-1);
   if(badWays.has(key(w))||badNodes.has(u)||badNodes.has(v)){badEdges.push(id);continue;}
   const policy=restrictions(t);if(!policy.forward&&!policy.reverse)continue;
   const e={id,w,p,q,u,v,d:metres(p,q),gs:gauges(t.gauge),policy};
   const reverseLink=(n,x)=>{if(!reverseAdj.has(n))reverseAdj.set(n,[]);reverseAdj.get(n).push(x);};
   segments.push(e);
   if(policy.forward){link(u,{...e,to:v});reverseLink(v,{...e,to:u});}
   if(policy.reverse){link(v,{...e,to:u});reverseLink(u,{...e,to:v});}
  }
 }
 return {nodes,adj,reverseAdj,segments,gradeTransitions,gradeConflicts:{nodes:[...badNodes].sort(),ways:[...badWays].sort(),edges:badEdges.sort()}};
}
function projection(s,e){
 const c=Math.cos(s.lat*Math.PI/180),x=(e.q.lon-e.p.lon)*c,y=e.q.lat-e.p.lat;
 const den=x*x+y*y,t=den?Math.max(0,Math.min(1,((s.lon-e.p.lon)*c*x+(s.lat-e.p.lat)*y)/den)):0;
 const p={lat:e.p.lat+t*(e.q.lat-e.p.lat),lon:e.p.lon+t*(e.q.lon-e.p.lon)};
 return {e,t,p,d:metres(s,p),node:t===0?e.u:t===1?e.v:null};
}
// Conservative local station group proof: same source way or explicit
// crossover connections, shared node IDs, one explicit gauge and grade.
function localGroup(graph,s,close,sg){
 const all=close.map(c=>c.e),same=all[0].gs;
 if(same.length!==1||sg.length&&!sg.includes(same[0]))return null;
 const grade=e=>JSON.stringify([!!positive(e.w.tags.bridge),!!positive(e.w.tags.tunnel),String(e.w.tags.layer||'0')]);
 const scope=networkScope(all[0].w.tags).scope,g=grade(all[0]);
 const allowed=e=>e.policy.forward&&e.policy.reverse&&e.gs.length===1&&e.gs[0]===same[0]&&grade(e)===g&&networkScope(e.w.tags).scope===scope&&metres(s,e.p)<=500&&metres(s,e.q)<=500;
 if(!all.every(allowed))return null;
 const ways=new Set(all.map(e=>e.w.id)),target=new Set(all.map(e=>e.id));
 const seen=new Map([[all[0].id,{e:all[0],d:all[0].d}]]),pending=[all[0].id],proof=new Set();
 // Bound proof path length and neighborhood; unknown gauge is not proof.
 while(pending.length){
  pending.sort((a,b)=>seen.get(b).d-seen.get(a).d);
  const id=pending.pop(),{e,d}=seen.get(id);
  if(proof.has(id)||d>1000)continue;
  proof.add(id);
  if(proof.size>128)return null;
  if([...target].every(k=>proof.has(k)))return {sg:[same[0]],nodes:[...new Set([...proof].flatMap(k=>{const x=seen.get(k).e;return [x.u,x.v]}))]};
  for(const n of [e.u,e.v])for(const x of graph.adj.get(n)||[]){
   if(x.id===id||!allowed(x)||(!ways.has(x.w.id)&&x.w.tags.service!=='crossover'))continue;
   if(x.w.id!==e.w.id&&x.w.tags.service!=='crossover'&&e.w.tags.service!=='crossover')continue;
   const nd=d+x.d;
   if(nd>1000||nd>=(seen.get(x.id)?.d??Infinity))continue;
   seen.set(x.id,{e:x,d:nd});pending.push(x.id);
  }
 }
 return null;
}
function attachment(graph,s){
 if(networkScope(s.tags).blocked)return {status:'attachment-network-blocked'};
 if(!traversable(s.tags))return {status:'attachment-unresolved'};
 if(!Number.isFinite(s.lat)||!Number.isFinite(s.lon))return {status:'attachment-missing'};
 const id=String(s.id),direct=(s.osm_type==='node'||(!s.osm_type&&/^\d+$/.test(id)))&&(graph.adj.has(id)||graph.reverseAdj.has(id));
 const sg=gauges(s.tags?.gauge);
 const compatible=e=>!sg.length||!e.gs.length||sg.some(g=>e.gs.includes(g));
 if(direct){
  const p=graph.nodes.get(id);
  if(metres(s,p)>20||![...(graph.adj.get(id)||[]),...(graph.reverseAdj.get(id)||[])].some(compatible))return {status:'attachment-conflict'};
  return {status:'ok',node:id,p,d:metres(s,p),sg,mode:'shared station node'};
 }
 const near=graph.segments.filter(compatible).map(e=>projection(s,e)).filter(c=>c.d<=500).sort((a,b)=>a.d-b.d);
 if(!near.length)return {status:'attachment-missing'};
 const best=near[0],close=near.filter(c=>c.d<=best.d+25);
 // Collapse only exact shared-node projections, not nearby parallel alignments.
 const candidates=new Map(close.map(c=>[c.node?'node:'+c.node:'edge:'+c.e.id,c]));
 if(candidates.size!==1){
  const group=localGroup(graph,s,close,sg);
  if(!group)return {status:'attachment-ambiguous',candidates:[...candidates.values()],sg};
  return {status:'ok',anchors:[...candidates.values()].map(c=>({...c,mode:'provisional local station track group'})),sg:group.sg,proofNodes:group.nodes};
 }
 return {...best,status:'ok',sg,mode:'provisional projected station'};
}

 // New staged manifests require explicit, graph-backed station association.
 // Historical manifests retain their explicitly provisional attachment behavior.
 const graphTagKeys='railway service gauge network operator station construction proposed disused abandoned construction:railway proposed:railway disused:railway abandoned:railway bridge tunnel layer'.split(' ');
 const explicitScope=t=>['ir','suburban'].includes(networkScope(t).scope)&&!networkScope(t).blocked;
 const directional=t=>{const r=restrictions(t);return !r.forward||!r.reverse||['forward','backward'].includes(t?.['railway:preferred_direction']);};
 function manifestAttachment(graph,s,m){
  if(!m||(!m.stationAssociationClaims&&!m.stationRoutingIncidence))return {status:'attachment-unresolved'};
  const unresolved=()=>({status:'attachment-unresolved'});
  if(networkScope(s.tags).blocked)return {status:'attachment-network-blocked'};
  const claims=m.stationAssociationClaims,inc=m.stationRoutingIncidence;
  if(claims?.schemaVersion!==1||inc?.schemaVersion!==1||
     !/^[a-f0-9]{64}$/.test(claims.sourceSha256||'')||
     claims.sourceSha256!==inc.sourceSha256||!/^[a-f0-9]{64}$/.test(inc.filteredInputSha256||'')||claims.filteredInputSha256!==inc.filteredInputSha256||
     inc.filteredInputSha256!==m.inputEvidence?.filteredInputSha256)return unresolved();
  const row=claims.stations?.[String(s.id)];
  if(row?.status!=='explicit-claim-pending-incidence'||row.claims?.length!==1||
     row.claims[0].reasons?.length||row.claims[0].stopMembers?.length!==1||
     row.claims[0].stationMembers?.length!==1)return unresolved();
  const claim=row.claims[0],member=claim.stationMembers[0],stop=claim.stopMembers[0];
  if(member.sourceId!==String(s.id)||member.type!==s.osm_type||
     !['','station'].includes(member.role)||stop.role!=='stop'||
     !explicitScope(s.tags)||!explicitScope(member.tags)||
     networkScope(s.tags).scope!==networkScope(member.tags).scope||
     networkScope(stop.tags).blocked||directional(stop.tags)||directional(member.tags)||directional(s.tags))return unresolved();
  const id=stop.nodeId,p=graph.nodes.get(id),edges=graph.adj.get(id)||[],raw=inc.nodes?.[id];
  if(!p||!edges.length||!Array.isArray(raw)||!raw.length||
     !Number.isFinite(s.lat)||!Number.isFinite(s.lon)||metres(s,p)>500||
     !Array.isArray(stop.location)||stop.location.length!==2||
     !stop.location.every(Number.isFinite)||metres(p,{lat:stop.location[1],lon:stop.location[0]})>2)return unresolved();
  const scope=networkScope(s.tags).scope,sg=gauges(s.tags?.gauge);
  const grade=e=>JSON.stringify([!!positive(e.w.tags.bridge),!!positive(e.w.tags.tunnel),String(e.w.tags.layer||'0')]);
  const gauge=edges[0].gs;
  if(gauge.length!==1||sg.length&&!sg.includes(gauge[0])||
     !edges.every(e=>e.gs.length===1&&e.gs[0]===gauge[0]&&networkScope(e.w.tags).scope===scope&&
       grade(e)===grade(edges[0])&&!directional(e.w.tags)))return unresolved();
  for(const t of [stop.tags,member.tags,s.tags]){
   const g=gauges(t?.gauge),ns=networkScope(t).scope;
   if((t?.gauge!==undefined&&!g.includes(gauge[0]))||(ns!=='unknown'&&ns!==scope)||
      ['bridge','tunnel','layer'].some(k=>t?.[k]!==undefined&&String(t[k])!==String(edges[0].w.tags[k]??'')))return unresolved();
  }
  // Every rail-like raw incidence must match an actual eligible graph edge,
  // including exact way/vertex/neighbor and classification. Unknown, excluded,
  // partially emitted or incompatible rail incidences cannot establish ownership.
  const expected=new Set();
  for(const r of raw){
   const t=r.tags||{};
   const railLike=!!t.railway||['construction','proposed','disused','abandoned'].some(k=>t[k+':railway']);
   if(!railLike)continue;
   if(!eligible(t)||!explicitScope(t)||networkScope(t).scope!==scope||directional(t))return unresolved();
   for(const [delta,neighbor] of [[-1,r.previousNode],[1,r.nextNode]]){
    if(neighbor===null)continue;
    const matches=edges.filter(e=>e.w.id===r.wayId&&
      (delta<0?e.q.nodeId===id&&e.q.vertexIndex===r.nodeIndex&&e.p.nodeId===String(neighbor):
       e.p.nodeId===id&&e.p.vertexIndex===r.nodeIndex&&e.q.nodeId===String(neighbor))&&
       graphTagKeys.every(k=>e.w.tags[k]===t[k])&&tagsKey(restrictionTags(e.w.tags))===tagsKey(restrictionTags(t)));
    if(matches.length!==1||expected.has(matches[0].id))return unresolved();
    expected.add(matches[0].id);
   }
  }
  if(expected.size!==edges.length||!edges.every(e=>expected.has(e.id)))return unresolved();
  return {status:'ok',node:id,p,d:metres(s,p),sg:[gauge[0]],mode:'OSM explicit stop-area node (not official)',proofNodes:[id,...edges.map(e=>e.to)]};
 }

// Explicit selection is a provisional endpoint, not evidence of station ownership.
function snapshotIdentity(m){
 const sha=m?.inputEvidence?.filteredInputSha256,set=m?.restrictionResourceSetSha256;
 if(m?.topologySchemaVersion!==2||m.restrictionEvidenceVersion!==1||!m.generated||(!m.fixture&&(!/^[a-f0-9]{64}$/.test(sha||'')||!/^[a-f0-9]{64}$/.test(set||''))))return null;
 if(set!==undefined&&!/^[a-f0-9]{64}$/.test(set))return null;
 return JSON.stringify([2,m.generated,sha||'fixture',!!m.fixture,m.restrictionEvidenceVersion,set||'in-memory-fixture']);
}
const stationBinding=s=>JSON.stringify([String(s.id),s.osm_type||'',s.lat,s.lon,tagsKey(s.tags)]);
function anchorCandidates(graph,s,snapshot){
 if(!snapshot||networkScope(s.tags).blocked||!traversable(s.tags))return [];
 const sg=gauges(s.tags?.gauge),st=s.tags||{};
 const near=graph.segments.filter(e=>!e.w.tags.service&&e.gs.length===1&&(!sg.length||sg.includes(e.gs[0]))&&['bridge','tunnel','layer'].every(k=>!st[k]||String(st[k])===String(e.w.tags[k]||'')))
  .map(e=>projection(s,e)).filter(c=>c.d<=500).sort((a,b)=>a.d-b.d||a.e.id.localeCompare(b.e.id));
 if(!near.length)return [];
 return near.filter(c=>c.d<=near[0].d+25).map(c=>{
  const e=c.e,t=e.w.tags;
  return {selection:{snapshot,station:stationBinding(s),edgeId:e.id,gauge:e.gs[0],geometry:JSON.stringify([e.u,e.v,e.p.lat,e.p.lon,e.q.lat,e.q.lon,tagsKey(t)]),t:c.t},point:[c.p.lat,c.p.lon],points:[[e.p.lat,e.p.lon],[e.q.lat,e.q.lon]],metres:c.d,name:t.name||t.ref||'Unnamed mapped track',network:networkScope(t).scope};
 });
}
function selectedAttachment(graph,s,choice,snapshot,manifest){
 if(!snapshotIdentity(manifest)||snapshot!==snapshotIdentity(manifest))return {status:'selected-anchor-invalid'};
 const ordinary=manifestAttachment(graph,s,manifest);
 if(ordinary.status==='attachment-conflict'||ordinary.status==='attachment-network-blocked'||ordinary.mode==='shared station node'||ordinary.mode==='OSM explicit stop-area node (not official)')return {status:'selected-anchor-invalid'};
 if(!choice||!snapshot||choice.snapshot!==snapshot||choice.station!==stationBinding(s))return {status:'selected-anchor-invalid'};
 const match=anchorCandidates(graph,s,snapshot).find(c=>c.selection.edgeId===choice.edgeId&&c.selection.geometry===choice.geometry&&c.selection.gauge===choice.gauge&&c.selection.t===choice.t);
 if(!match)return {status:'selected-anchor-invalid'};
 const e=graph.segments.find(e=>e.id===choice.edgeId),c=projection(s,e);
 return {...c,node:null,status:'ok',sg:[choice.gauge],mode:'provisional user-selected track',selectedEdgeId:e.id};
}
async function loadAnchorChoices(manifest,a,b,fetchTile,{limit=48,active=()=>true}={}){
 if(!active())return {status:'cancelled'};
 const snapshot=snapshotIdentity(manifest);
 if(!snapshot)return {status:'restriction-evidence-unverified'};
 const {ordered,required}=tilePlan(manifest.cells,a,b),available=new Set(ordered),rows=[],loaded=new Set();
 if(required>limit)return {status:'incomplete'};
 for(let i=0;i<required;i+=8)if(!await addTiles(ordered.slice(i,Math.min(i+8,required)),rows,loaded,fetchTile,active))return {status:'cancelled'};
 while(active()){
  const evidence=incidenceEvidence(endpointIncidence(rows,[a,b]),available,loaded);
  if(evidence.invalid||evidence.missing.length>limit-loaded.size)return {status:'incomplete'};
  if(evidence.missing.length){
   for(let i=0;i<evidence.missing.length;i+=8)if(!await addTiles(evidence.missing.slice(i,i+8),rows,loaded,fetchTile,active))return {status:'cancelled'};
   continue;
  }
  const graph=build(rows);
  return {status:'ok',choices:[a,b].map(s=>{const ordinary=manifestAttachment(graph,s,manifest);return {status:ordinary.status,candidates:['attachment-ambiguous','attachment-unresolved'].includes(ordinary.status)?anchorCandidates(graph,s,snapshot):[]};}),loaded:loaded.size};
 }
 return {status:'cancelled'};
}
function route(rows,a,b,options={}){
 const graph=build(rows);
 return {...routeGraph(graph,a,b,options),gradeConflicts:graph.gradeConflicts};
}
function routeGraph(graph,a,b,{selections=[],snapshot=null,manifest=null}={}){
 const identity=snapshotIdentity(manifest);
 if(!identity)return {status:'restriction-evidence-unverified'};
 if(selections.some(Boolean)&&snapshot!==identity)return {status:'selected-anchor-invalid'};
 const ac=selections[0]?selectedAttachment(graph,a,selections[0],snapshot,manifest):manifestAttachment(graph,a,manifest),bc=selections[1]?selectedAttachment(graph,b,selections[1],snapshot,manifest):manifestAttachment(graph,b,manifest);
 if(ac.status!=='ok'||bc.status!=='ok')return {status:ac.status!=='ok'?ac.status:bc.status};
 const nodes=new Map(graph.nodes),adj=new Map([...graph.adj].map(([n,es])=>[n,es.slice()]));
 const start='@start',end='@end';
 const link=(u,to,d,e)=>{if(!adj.has(u))adj.set(u,[]);adj.get(u).push({to,d,gs:e?.gs||[],w:e?.w,connector:!e});};
 const choices=c=>c.anchors||[c],anchors=new Map();
 const attach=(c,k,from)=>choices(c).map((x,i)=>{
  const v=k+':'+i;nodes.set(v,x.p);anchors.set(v,x);
  if(from)link(k,v,0);else link(v,k,0);
  if(x.node){if(from)link(v,x.node,0);else link(x.node,v,0);}
  else if(from){
   if(x.e.policy.reverse||x.t===0)link(v,x.e.u,x.t*x.e.d,x.e);
   if(x.e.policy.forward||x.t===1)link(v,x.e.v,(1-x.t)*x.e.d,x.e);
  }else{
   if(x.e.policy.forward||x.t===0)link(x.e.u,v,x.t*x.e.d,x.e);
   if(x.e.policy.reverse||x.t===1)link(x.e.v,v,(1-x.t)*x.e.d,x.e);
  }
  return [v,x];
 });
 const starts=attach(ac,start,true),ends=attach(bc,end,false);
 for(const [u,x] of starts)for(const [v,y] of ends)
  if(!x.node&&!y.node&&x.e.id===y.e.id&&((y.t>=x.t&&x.e.policy.forward)||(y.t<=x.t&&x.e.policy.reverse)))link(u,v,Math.abs(x.t-y.t)*x.e.d,x.e);
 const heap=[],best=new Map(),prev=new Map(),states=new Map(),stateKey=(n,g)=>JSON.stringify([n,g]);
 function push(x){let i=heap.length;heap.push(x);while(i){const j=(i-1)>>1;if(heap[j].d<=x.d)break;heap[i]=heap[j];i=j;}heap[i]=x;}
 function pop(){const top=heap[0],x=heap.pop();if(heap.length){let i=0;while(i*2+1<heap.length){let j=i*2+1;if(j+1<heap.length&&heap[j+1].d<heap[j].d)j++;if(heap[j].d>=x.d)break;heap[i]=heap[j];i=j;}heap[i]=x;}return top;}
 function add(n,g,d,prior,e){const k=stateKey(n,g);if(d>=(best.get(k)??Infinity))return;const s={n,g,d,k};best.set(k,d);states.set(k,s);if(prior)prev.set(k,{prior:prior.k,e});push(s);}
 for(const g of ac.sg.length?ac.sg:[null])add(start,g,0);
 let final=null;
 while(heap.length){
  const s=pop();if(best.get(s.k)!==s.d)continue;
  if(s.n===end){if(!bc.sg.length||s.g===null||bc.sg.includes(s.g)){final=s;break;}continue;}
  for(const e of adj.get(s.n)||[]){
   const choices=e.gs.length?(s.g===null?e.gs:e.gs.filter(g=>g===s.g)):[s.g];
   for(const g of choices)add(e.to,g,s.d+e.d,s,e);
  }
 }
 if(!final||final.d<=0)return {status:'no-path'};
 const points=[],ways=[],usedNodes=new Set(),selected=[];let unknown=false,k=final.k;
 for(const c of [ac,bc]){
  for(const n of c.proofNodes||[])usedNodes.add(n);
  for(const x of choices(c))if(x.e){usedNodes.add(x.e.u);usedNodes.add(x.e.v);}
 }
 while(k){const s=states.get(k),p=nodes.get(s.n);if(p)points.push([p.lat,p.lon]);if(anchors.has(s.n))selected.push(anchors.get(s.n));usedNodes.add(s.n);const step=prev.get(k);if(!step)break;if(!step.e.connector){ways.push(step.e.w);if(!step.e.gs.length)unknown=true;}k=step.prior;}
 points.reverse();ways.reverse();selected.reverse();
 return {status:'ok',points:points.filter((p,i)=>!i||p[0]!==points[i-1][0]||p[1]!==points[i-1][1]),km:final.d/1000,ways,unknownAccess:ways.some(w=>restrictions(w.tags).unknownAccess),unknownDirection:ways.some(w=>restrictions(w.tags).unknownDirection),gradeTransitions:usedTransitions(graph,usedNodes),incidenceNodes:incidenceNodes(graph,usedNodes),gauge:final.g,unknownGauge:unknown,unknownNetwork:ways.some(w=>networkScope(w.tags).scope==='unknown')||[a,b].some(s=>networkScope(s.tags).scope==='unknown'),attachments:selected.map(c=>({mode:c.mode,metres:c.d,selectedEdgeId:c.selectedEdgeId}))};
}
// Full-run bbox indexing includes floor(lat),floor(lon) for every incident
// run. Also load any indexed lower-side neighbors at integer boundaries.
function usedTransitions(graph,ids){
 return [...new Set(ids)].filter(n=>graph.gradeTransitions.has(n)).map(n=>graph.nodes.get(n));
}
// Every real vertex of a traversed or projected edge needs its complete
// local incidence set, not just already-observed exceptional transitions.
function incidenceNodes(graph,ids){
 return [...new Set(ids)].filter(n=>graph.nodes.has(n)&&valid(graph.nodes.get(n))).map(n=>graph.nodes.get(n));
}
function incidenceEvidence(result,available,loaded){
 const missing=new Set();let invalid=false;
 for(const p of result.incidenceNodes){
  const y=Math.floor(p.lat),x=Math.floor(p.lon);
  if(!available.has(y+'_'+x))invalid=true;
  for(const yy of p.lat===y?[y-1,y]:[y])for(const xx of p.lon===x?[x-1,x]:[x]){
   const k=yy+'_'+xx;if(available.has(k)&&!loaded.has(k))missing.add(k);
  }
 }
 return {invalid,missing:[...missing].sort()};
}
// Before rejecting an ambiguous endpoint, prove incidence at all potentially
// relevant raw edge endpoints, including edges currently removed by grade
// conflicts. A later tile can restore or invalidate one of those candidates.
// Full-run bbox indexing plus the complete endpoint envelope supplies these
// raw edges; local-group proof edges also lie wholly within that envelope.
function endpointIncidence(rows,stations){
 const nodes=new Map();
 for(const w of unique(rows)){
  if(!eligible(w.tags||{}))continue;
  const g=w.geometry;
  for(let i=1;i<g.length;i++){
   const p=g[i-1],q=g[i];
   if(stations.some(s=>String(s.id)===p.nodeId||String(s.id)===q.nodeId||projection(s,{p,q,u:p.nodeId,v:q.nodeId}).d<=500)){
    nodes.set(p.nodeId,p);nodes.set(q.nodeId,q);
   }
  }
 }
 return {incidenceNodes:[...nodes.values()]};
}
async function addTiles(batch,rows,loaded,fetchTile,active){
 if(!active())return false;
 const chunks=await Promise.all(batch.map(fetchTile));
 if(!active())return false;
 for(const chunk of chunks){if(!Array.isArray(chunk))throw Error('Invalid topology tile');rows.push(...chunk);}
 for(const k of batch)loaded.add(k);
 return true;
}
// A tile stores every complete run whose bounding box intersects it. Every
// available tile intersecting the 500 m attachment envelope must be loaded
// before evaluating either station, even if an earlier batch contains a path.
function tilePlan(cells,a,b){
 const scale=Math.max(.01,Math.cos((a.lat+b.lat)*Math.PI/360));
 const vx=(b.lon-a.lon)*scale,vy=b.lat-a.lat,den=vx*vx+vy*vy;
 const bounds=s=>{
  // Slightly over 500 m; use the poleward latitude for a conservative longitude span.
  const dy=.0046,dx=dy/Math.max(.000001,Math.cos(Math.min(89.9999,Math.abs(s.lat)+dy)*Math.PI/180));
  return {y0:Math.floor(s.lat-dy),y1:Math.floor(s.lat+dy),x0:Math.floor(s.lon-dx),x1:Math.floor(s.lon+dx)};
 };
 const boxes=[bounds(a),bounds(b)];
 const scored=[...new Set(cells)].map(k=>{
  const [y,x]=k.split('_').map(Number);
  const required=boxes.some(q=>y>=q.y0&&y<=q.y1&&x>=q.x0&&x<=q.x1);
  const px=(x+.5-a.lon)*scale,py=y+.5-a.lat,t=den?Math.max(0,Math.min(1,(px*vx+py*vy)/den)):0;
  // Corridor before off-corridor expansion, ties progress from both ends.
  return {k,required,corridor:Math.hypot(px-t*vx,py-t*vy),endpoint:Math.min(Math.hypot(px,py),Math.hypot(px-vx,py-vy))};
 });
 scored.sort((a,b)=>Number(b.required)-Number(a.required)||a.corridor-b.corridor||a.endpoint-b.endpoint||a.k.localeCompare(b.k));
 return {ordered:scored.map(t=>t.k),required:scored.filter(t=>t.required).length};
}
async function loadRoute(manifest,a,b,fetchTile,{limit=48,active=()=>true,selections=[]}={}){
 if(!active())return {status:'cancelled'};
 const identity=snapshotIdentity(manifest);
 if(!identity)return {status:'restriction-evidence-unverified'};
 if(selections.some(c=>c&&c.snapshot!==identity))return {status:'selected-anchor-invalid'};
 const {ordered,required}=tilePlan(manifest.cells,a,b);
 const rows=[],loaded=new Set(),available=new Set(ordered);
 const meta=()=>({loaded:loaded.size,total:ordered.length,bounded:loaded.size<ordered.length,endpointTiles:required});
 let result={status:'no-path'},priority=[];
 // Rebuild after fetching evidence: a third incidence can invalidate a path.
 while(true){
  if(!active())return {status:'cancelled'};
  const endpointsComplete=ordered.slice(0,required).every(k=>loaded.has(k));
  if(endpointsComplete&&loaded.size){
   if(selections.some(Boolean)||manifest.stationAssociationClaims||manifest.stationRoutingIncidence){
    const evidence=incidenceEvidence(endpointIncidence(rows,[a,b]),available,loaded);
    if(evidence.invalid||evidence.missing.length>limit-loaded.size)return {status:'incomplete',detail:'grade-incidence-incomplete',...meta()};
    if(evidence.missing.length){if(!await addTiles(evidence.missing.slice(0,8),rows,loaded,fetchTile,active))return {status:'cancelled'};continue;}
   }
   result=route(rows,a,b,{selections,snapshot:snapshotIdentity(manifest),manifest});
   if(result.status==='selected-anchor-invalid')return {...result,...meta()};
   if(result.status==='ok'){
    const evidence=incidenceEvidence(result,available,loaded);
    if(evidence.invalid||evidence.missing.length>limit-loaded.size)
     return {status:'incomplete',detail:'grade-incidence-incomplete',gradeConflicts:result.gradeConflicts,...meta()};
    if(!evidence.missing.length)return {...result,...meta()};
    priority=evidence.missing;
   }else if(['attachment-ambiguous','attachment-unresolved'].includes(result.status)){
    const evidence=incidenceEvidence(endpointIncidence(rows,[a,b]),available,loaded);
    if(evidence.invalid||evidence.missing.length>limit-loaded.size)
     return {status:'incomplete',detail:'grade-incidence-incomplete',gradeConflicts:result.gradeConflicts,...meta()};
    if(!evidence.missing.length)return {...result,...meta()};
    priority=evidence.missing;
   }else priority=[];
  }
  if(loaded.size>=limit||loaded.size>=ordered.length)
   return {...result,status:loaded.size<ordered.length?'incomplete':result.status,detail:!endpointsComplete?'endpoint-neighborhood-incomplete':result.status,...meta()};
  const batch=(priority.length?priority:ordered.filter(k=>!loaded.has(k))).slice(0,Math.min(8,limit-loaded.size));
  if(!await addTiles(batch,rows,loaded,fetchTile,active))return {status:'cancelled'};
 }
}

/* A section must contain exactly the clicked run edge. Search both sides with
 * that edge removed and one fixed gauge, then reject intersecting approaches. */
function section(rows,stations,clicked,point,manifest=null){
 const graph=build(rows);
 return {...sectionGraph(graph,stations,clicked,point,manifest),gradeConflicts:graph.gradeConflicts};
}
function sectionGraph(graph,stations,clicked,point,manifest){
 if(!snapshotIdentity(manifest))return {status:'restriction-evidence-unverified'};
 const taps=graph.segments.filter(e=>key(e.w)===key(clicked)).map(e=>projection(point,e)).sort((a,b)=>a.d-b.d);
 if(!taps.length||taps[0].d>100)return {status:'clicked-edge-unavailable'};
 const tap=taps[0],edge=tap.e,budget=35000;
 if(taps[1]&&taps[1].d<=tap.d+1)return {status:'clicked-edge-ambiguous'};
 if(tap.t*edge.d>budget||(1-tap.t)*edge.d>budget)return {status:'section-bound'};
 const terms=new Map(),known=new Set(edge.gs);
 const add=(n,t)=>{if(!terms.has(n))terms.set(n,[]);terms.get(n).push(t);};
 function terminal(s,c,ambiguous,sg){
  if(c.node){add(c.node,{s,c,ambiguous,sg,d:0});return true;}
  if(!c.e)return true;
  if(c.e.id===edge.id)return false;
  add(c.e.u,{s,c,ambiguous,sg,d:c.t*c.e.d,e:c.e});
  add(c.e.v,{s,c,ambiguous,sg,d:(1-c.t)*c.e.d,e:c.e});return true;
 }
 for(const s of stations){
  if(!Number.isFinite(s.lat)||!Number.isFinite(s.lon)||networkScope(s.tags).blocked||metres(s,tap.p)>budget+500)continue;
  let c=manifestAttachment(graph,s,manifest);
  // A nearby unresolved station is an ambiguity barrier, never a section terminal.
  if(c.status==='attachment-unresolved'){
   const provisional=attachment(graph,s);
   if(provisional.status==='ok')c={status:'attachment-ambiguous',candidates:provisional.anchors||[provisional],sg:provisional.sg};
   else c=provisional;
  }
  for(const g of c.sg||gauges(s.tags?.gauge))known.add(g);
  if(c.status==='ok'){for(const x of c.anchors||[c])if(!terminal(s,{...x,proofNodes:c.proofNodes},false,c.sg))return {status:'station-inside-clicked-edge'};}
  else if(c.status==='attachment-ambiguous'){
   for(const candidate of c.candidates)if(!terminal(s,candidate,true,c.sg))return {status:'attachment-ambiguous'};
  }else if(c.status==='attachment-conflict'){
   const n=String(s.id);if(graph.adj.has(n))add(n,{s,c:{node:n,p:graph.nodes.get(n)},ambiguous:true,sg:[],d:0});
  }
 }
 for(const e of graph.segments)for(const g of e.gs)known.add(g);
 const permits=(gs,g)=>!gs.length||(g!==null&&gs.includes(g));
 function side(start,other,g,remaining,inbound){
  const heap=[],dist=new Map(),prev=new Map();let nearest=null,tied=false;
  const push=x=>{let i=heap.length;heap.push(x);while(i){const j=(i-1)>>1;if(heap[j].d<=x.d)break;heap[i]=heap[j];i=j;}heap[i]=x;};
  const pop=()=>{const top=heap[0],x=heap.pop();if(heap.length){let i=0;while(i*2+1<heap.length){let j=i*2+1;if(j+1<heap.length&&heap[j+1].d<heap[j].d)j++;if(heap[j].d>=x.d)break;heap[i]=heap[j];i=j;}heap[i]=x;}return top;};
  dist.set(start,0);push({n:start,d:0});
  while(heap.length){
   const {n,d}=pop();if(d!==dist.get(n))continue;
   if(d>remaining||nearest&&d>nearest.d+1)break;
   for(const t of terms.get(n)||[]){
    if(!permits(t.sg,g)||t.e&&(!permits(t.e.gs,g)||t.e.u===other||t.e.v===other))continue;
    if(t.e&&!t.ambiguous&&t.d>0){
     // Inbound path runs terminal -> n, outbound runs n -> terminal.
     const along=inbound?n===t.e.v:n===t.e.u;
     if(along?!t.e.policy.forward:!t.e.policy.reverse)continue;
    }
    const total=d+t.d;if(total>remaining)continue;
    if(!nearest||total<nearest.d-1){nearest={...t,n,d:total};tied=false;}
    else if(Math.abs(total-nearest.d)<=1&&(String(t.s.id)!==String(nearest.s.id)||t.ambiguous||nearest.ambiguous))tied=true;
   }
   for(const e of (inbound?graph.reverseAdj:graph.adj).get(n)||[]){
    if(e.id===edge.id||e.to===other||!permits(e.gs,g))continue;
    const nd=d+e.d;if(nd>remaining||nd>=(dist.get(e.to)??Infinity))continue;
    dist.set(e.to,nd);prev.set(e.to,{n,e});push({n:e.to,d:nd});
   }
  }
  if(!nearest)return {status:'dead-end'};
  if(tied||nearest.ambiguous)return {status:'attachment-ambiguous'};
  const ns=[nearest.n],es=[];let n=nearest.n;
  while(n!==start){const p=prev.get(n);if(!p)return {status:'dead-end'};es.push(p.e);n=p.n;ns.push(n);}
  ns.reverse();es.reverse();
  const points=ns.map(n=>graph.nodes.get(n));
  if(nearest.e){es.push(nearest.e);points.push(nearest.c.p);}
  return {status:'ok',s:nearest.s,ns,es,points,d:nearest.d,proofNodes:nearest.c.proofNodes||[],mode:nearest.c.mode||'provisional projected station'};
 }
 const choices=edge.gs.length?edge.gs:known.size?[...known]:[null];
 function attempt(forward){
 const results=[];let failure='dead-end';
 for(const g of choices){
  const left=side(edge.u,edge.v,g,budget-tap.t*edge.d,forward),right=side(edge.v,edge.u,g,budget-(1-tap.t)*edge.d,!forward);
  if(left.status!=='ok'||right.status!=='ok'){if(left.status==='attachment-ambiguous'||right.status==='attachment-ambiguous')failure='attachment-ambiguous';continue;}
  const ns=new Set(left.ns),es=new Set(left.es.map(e=>e.id));
  if(String(left.s.id)===String(right.s.id)||right.ns.some(n=>ns.has(n))||right.es.some(e=>es.has(e.id))){failure='overlapping-approaches';continue;}
  const used=[...left.es,edge,...right.es],points=[...left.points.slice().reverse(),...right.points].map(p=>[p.lat,p.lon]);
  results.push({status:'ok',a:forward?left.s:right.s,b:forward?right.s:left.s,points:forward?points:points.slice().reverse(),unknownAccess:used.some(e=>e.policy.unknownAccess),unknownDirection:used.some(e=>e.policy.unknownDirection),km:(left.d+edge.d+right.d)/1000,edgeId:edge.id,gradeTransitions:usedTransitions(graph,used.flatMap(e=>[e.u,e.v])),incidenceNodes:incidenceNodes(graph,[...used.flatMap(e=>[e.u,e.v]),...left.proofNodes,...right.proofNodes]),gauge:g,unknownGauge:used.some(e=>!e.gs.length),unknownNetwork:used.some(e=>networkScope(e.w.tags).scope==='unknown')||[left.s,right.s].some(s=>networkScope(s.tags).scope==='unknown'),attachments:forward?[left.mode,right.mode]:[right.mode,left.mode],signature:JSON.stringify([String(left.s.id),String(right.s.id),points,used.map(e=>e.id)])});
 }
 if(!results.length)return {status:failure};
 results.sort((a,b)=>a.km-b.km);
 if(results.some(r=>Math.abs(r.km-results[0].km)<=.001&&r.signature!==results[0].signature))return {status:'section-ambiguous'};
 const {signature,...result}=results[0];return result;
 }
 const primary=attempt(edge.policy.forward);
 if(edge.policy.forward&&edge.policy.reverse&&primary.status==='dead-end')return attempt(false);
 return primary;
}
async function loadSection(manifest,stations,clicked,point,fetchTile,{active=()=>true,limit=48}={}){
 if(!active())return {status:'cancelled'};
 if(!snapshotIdentity(manifest))return {status:'restriction-evidence-unverified'};
 // Full-run indexing supplies every edge in the 35 km envelope, plus 500 m
 // station attachment and 100 m click tolerance. Load all cells before search.
 const dy=.325,dx=dy/Math.max(.000001,Math.cos(Math.min(89.9999,Math.abs(point.lat)+dy)*Math.PI/180));
 const cells=[...new Set(manifest.cells)].filter(k=>{const [y,x]=k.split('_').map(Number);return y>=Math.floor(point.lat-dy)&&y<=Math.floor(point.lat+dy)&&x>=Math.floor(point.lon-dx)&&x<=Math.floor(point.lon+dx);});
 if(cells.length>limit||!cells.length)return {status:'incomplete'};
 const rows=[],loaded=new Set(),available=new Set(manifest.cells);
 for(let i=0;i<cells.length;i+=8)
  if(!await addTiles(cells.slice(i,i+8),rows,loaded,fetchTile,active))return {status:'cancelled'};
 while(true){
  if(!active())return {status:'cancelled'};
  const result=section(rows,stations,clicked,point,manifest);
  if(result.status!=='ok')return {...result,loaded:loaded.size};
  const evidence=incidenceEvidence(result,available,loaded);
  if(evidence.invalid||evidence.missing.length>limit-loaded.size)
   return {status:'incomplete',detail:'grade-incidence-incomplete',gradeConflicts:result.gradeConflicts,loaded:loaded.size};
  if(!evidence.missing.length)return {...result,loaded:loaded.size};
  for(let i=0;i<evidence.missing.length;i+=8)
   if(!await addTiles(evidence.missing.slice(i,i+8),rows,loaded,fetchTile,active))return {status:'cancelled'};
 }
}
return {key,unique,build,route,loadRoute,loadAnchorChoices,tilePlan,networkScope,lifecycle,section,loadSection};
})();
