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
const eligible=t=>!networkScope(t).blocked&&['rail','narrow_gauge'].includes(t?.railway)&&!['construction','proposed','construction:railway','proposed:railway','disused:railway','abandoned:railway'].some(k=>positive(t[k]))&&(!t.service||t.service==='crossover');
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
 const nodes=new Map(),adj=new Map(),segments=[],grade=new Map();
 const link=(u,e)=>{if(!adj.has(u))adj.set(u,[]);adj.get(u).push(e);};
 for(const w of unique(rows)){
  const g=w.geometry,t=w.tags||{};
  for(const p of g){
   const old=nodes.get(p.nodeId);
   if(old&&(old.lat!==p.lat||old.lon!==p.lon))throw Error('Conflicting coordinates at node '+p.nodeId);
   nodes.set(p.nodeId,p);
  }
  if(!eligible(t))continue;
  for(const p of g){
   const kind=positive(t.bridge)?'bridge':positive(t.tunnel)?'tunnel':null;
   if(positive(t.bridge)&&positive(t.tunnel))throw Error('Conflicting grade tags on '+key(w));
   if(kind){const old=grade.get(p.nodeId);if(old&&(old.kind!==kind||(old.layer&&t.layer&&old.layer!==t.layer)))throw Error('Conflicting grade evidence at node '+p.nodeId);grade.set(p.nodeId,{kind,layer:t.layer||old?.layer});}
  }
  for(let i=1;i<g.length;i++){
   const p=g[i-1],q=g[i],u=p.nodeId,v=q.nodeId;if(u===v)continue;
   const e={id:key(w)+':'+(i-1),w,p,q,u,v,d:metres(p,q),gs:gauges(t.gauge)};
   segments.push(e);link(u,{...e,to:v});link(v,{...e,to:u});
  }
 }
 return {nodes,adj,segments};
}
function projection(s,e){
 const c=Math.cos(s.lat*Math.PI/180),x=(e.q.lon-e.p.lon)*c,y=e.q.lat-e.p.lat;
 const den=x*x+y*y,t=den?Math.max(0,Math.min(1,((s.lon-e.p.lon)*c*x+(s.lat-e.p.lat)*y)/den)):0;
 const p={lat:e.p.lat+t*(e.q.lat-e.p.lat),lon:e.p.lon+t*(e.q.lon-e.p.lon)};
 return {e,t,p,d:metres(s,p),node:t===0?e.u:t===1?e.v:null};
}
function attachment(graph,s){
 if(networkScope(s.tags).blocked)return {status:'attachment-network-blocked'};
 if(!Number.isFinite(s.lat)||!Number.isFinite(s.lon))return {status:'attachment-missing'};
 const id=String(s.id),direct=(s.osm_type==='node'||(!s.osm_type&&/^\d+$/.test(id)))&&graph.adj.has(id);
 const sg=gauges(s.tags?.gauge);
 const compatible=e=>!sg.length||!e.gs.length||sg.some(g=>e.gs.includes(g));
 if(direct){
  const p=graph.nodes.get(id);
  if(metres(s,p)>20||!graph.adj.get(id).some(compatible))return {status:'attachment-conflict'};
  return {status:'ok',node:id,p,d:metres(s,p),sg,mode:'shared station node'};
 }
 const near=graph.segments.filter(compatible).map(e=>projection(s,e)).filter(c=>c.d<=500).sort((a,b)=>a.d-b.d);
 if(!near.length)return {status:'attachment-missing'};
 const best=near[0],close=near.filter(c=>c.d<=best.d+25);
 // Collapse only exact shared-node projections, not nearby parallel alignments.
 const candidates=new Map(close.map(c=>[c.node?'node:'+c.node:'edge:'+c.e.id,c]));
 if(candidates.size!==1)return {status:'attachment-ambiguous'};
 return {...best,status:'ok',sg,mode:'provisional projected station'};
}
function route(rows,a,b){
 const graph=build(rows),ac=attachment(graph,a),bc=attachment(graph,b);
 if(ac.status!=='ok'||bc.status!=='ok')return {status:ac.status!=='ok'?ac.status:bc.status};
 const {nodes,adj}=graph;
 const start='@start',end='@end';
 const link=(u,to,d,e)=>{if(!adj.has(u))adj.set(u,[]);adj.get(u).push({to,d,gs:e?.gs||[],w:e?.w,connector:!e});};
 const attach=(c,k,from)=>{
  nodes.set(k,c.p);
  if(c.node){if(from)link(k,c.node,0);else link(c.node,k,0);return;}
  if(from){link(k,c.e.u,c.t*c.e.d,c.e);link(k,c.e.v,(1-c.t)*c.e.d,c.e);}
  else{link(c.e.u,k,c.t*c.e.d,c.e);link(c.e.v,k,(1-c.t)*c.e.d,c.e);}
 };
 attach(ac,start,true);attach(bc,end,false);
 if(!ac.node&&!bc.node&&ac.e.id===bc.e.id)link(start,end,Math.abs(ac.t-bc.t)*ac.e.d,ac.e);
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
 const points=[],ways=[];let unknown=false,k=final.k;
 while(k){const s=states.get(k),p=nodes.get(s.n);points.push([p.lat,p.lon]);const step=prev.get(k);if(!step)break;if(!step.e.connector){ways.push(step.e.w);if(!step.e.gs.length)unknown=true;}k=step.prior;}
 points.reverse();ways.reverse();
 return {status:'ok',points:points.filter((p,i)=>!i||p[0]!==points[i-1][0]||p[1]!==points[i-1][1]),km:final.d/1000,ways,gauge:final.g,unknownGauge:unknown,unknownNetwork:ways.some(w=>networkScope(w.tags).scope==='unknown')||[a,b].some(s=>networkScope(s.tags).scope==='unknown'),attachments:[ac,bc].map(c=>({mode:c.mode,metres:c.d}))};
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
async function loadRoute(manifest,a,b,fetchTile,{limit=48,active=()=>true}={}){
 const {ordered,required}=tilePlan(manifest.cells,a,b);
 const rows=[];let loaded=0,result={status:'no-path'};
 // Load at most eight tiles at a time; stop after first connected bounded path
 // only after both endpoint attachment neighborhoods are complete.
 while(loaded<ordered.length&&loaded<limit){
  if(!active())return {status:'cancelled'};
  const batch=ordered.slice(loaded,Math.min(loaded+8,limit));
  const chunks=await Promise.all(batch.map(fetchTile));
  if(!active())return {status:'cancelled'};
  for(const chunk of chunks){if(!Array.isArray(chunk))throw Error('Invalid topology tile');rows.push(...chunk);}
  loaded+=batch.length;
  if(loaded<required)continue;
  result=route(rows,a,b);
  if(result.status==='ok')return {...result,loaded,total:ordered.length,bounded:loaded<ordered.length,endpointTiles:required};
 }
 return {...result,status:loaded<ordered.length?'incomplete':result.status,detail:loaded<required?'endpoint-neighborhood-incomplete':result.status,loaded,total:ordered.length,bounded:loaded<ordered.length,endpointTiles:required};
}
return {key,unique,build,route,loadRoute,tilePlan,networkScope};
})();
