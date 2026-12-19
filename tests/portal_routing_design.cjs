'use strict';
// Reference DESIGN model only. Not production routing, not actual railway evidence.
// Run node tests/portal_routing_design.cjs. All coordinates/edges below are synthetic.
function segmentHitsCell(a,b,y,x) {
 let lo=0,hi=1;
 for(const [v,d,min,max] of [[a[0],b[0]-a[0],y,y+1],[a[1],b[1]-a[1],x,x+1]]) {
  if(d===0){if(v<min||v>max)return false;continue;}
  const p=(min-v)/d,q=(max-v)/d;
  lo=Math.max(lo,Math.min(p,q));hi=Math.min(hi,Math.max(p,q));
  if(lo>hi)return false;
 }
 return true;
}
// A node's incidence directory must list every shard containing its outgoing edges.
// "complete" in fixtures is an oracle flag, NOT a way to infer real completeness.
function search(index,start,goal,opt={}) {
 const maxShards=opt.maxShards??8,maxStates=opt.maxStates??32,maxEdges=opt.maxEdges??64,maxBytes=opt.maxBytes??16384;
 const active=opt.active??(()=>true),clock=opt.clock??(()=>0),deadline=opt.deadline??Infinity;
 const dist=new Map([[start,0]]),pending=new Set([start]),cache=new Map(),seenEdges=new Map();
 let best=start===goal?0:Infinity,states=0,edges=0,bytes=0;
 const result=(status,reason)=>({status,reason,provisionalCost:Number.isFinite(best)?best:null,shards:cache.size,states,edges,bytes});
 const stop=()=>!active()?'cancelled':clock()>=deadline?'deadline':null;
 const incomplete=r=>result('search-incomplete',r);
 if(index.complete!==true)return incomplete('unproved-directory');
 while(pending.size) {
  let halted=stop();if(halted)return incomplete(halted);
  // Zero heuristic (Dijkstra): no corridor exclusion and no unjustified heuristic.
  const u=[...pending].sort((a,b)=>dist.get(a)-dist.get(b)||a.localeCompare(b))[0];
  if(dist.get(u)>=best)return result('fixture-shortest','frontier-bound');
  if(states>=maxStates)return incomplete('state-cap');
  pending.delete(u);states++;
  const inc=index.incidence[u];
  if(!inc||inc.complete!==true||!Array.isArray(inc.shards))return incomplete('missing-incidence');
  const adjacent=new Map();
  for(const key of new Set(inc.shards)){
   halted=stop();if(halted)return incomplete(halted);
   if(!cache.has(key)){
    if(cache.size>=maxShards)return incomplete('shard-cap');
    const d=index.read(key);
    halted=stop();if(halted)return incomplete(halted);
    if(!d||d.snapshot!==index.snapshot||d.complete!==true||!Array.isArray(d.edges))return incomplete('missing-or-stale-shard');
    if(!Number.isSafeInteger(d.bytes)||d.bytes<0||bytes+d.bytes>maxBytes)return incomplete('byte-cap');
    bytes+=d.bytes;cache.set(key,d);
   }
   for(const e of cache.get(key).edges){
    halted=stop();if(halted)return incomplete(halted);
    if(edges>=maxEdges)return incomplete('edge-cap');edges++;
    if(!e||typeof e.id!=='string'||typeof e.from!=='string'||typeof e.to!=='string'||!Number.isFinite(e.cost)||e.cost<0)return incomplete('bad-edge');
    const payload=JSON.stringify([e.from,e.to,e.cost]);
    if(seenEdges.has(e.id)&&seenEdges.get(e.id)!==payload)return incomplete('conflicting-edge');
    seenEdges.set(e.id,payload);
    if(e.from===u)adjacent.set(e.id,e);
   }
  }
  for(const e of adjacent.values()){
   halted=stop();if(halted)return incomplete(halted);
   const v=e.to,nd=dist.get(u)+e.cost;
   if(!Number.isFinite(nd))return incomplete('cost-overflow');
   if(nd<(dist.get(v)??Infinity)){
    dist.set(v,nd);pending.add(v);if(v===goal)best=nd;
   }
  }
 }
 return Number.isFinite(best)?result('fixture-shortest','frontier-exhausted'):result('fixture-no-path','frontier-exhausted');
}
function runChecks(check){
 let n=0;const ok=(v,msg)=>{check(v,msg);n++;};
 const edge=(id,from,to,cost)=>({id,from,to,cost});
 const E={corr:[edge('w1:0:0','A','B',8),edge('w2:0:0','B','Z',8)],off:[edge('w3:0:0','A','C',2),edge('w4:0:0','C','D',2),edge('w5:0:0','D','Z',2)]};
 const shard=(edges,snapshot='fixture')=>({snapshot,complete:true,bytes:100,edges});
 const idx=(over={})=>({snapshot:'fixture',complete:true,incidence:{A:{complete:true,shards:['corr','off']},B:{complete:true,shards:['corr']},C:{complete:true,shards:['off']},D:{complete:true,shards:['off']},Z:{complete:true,shards:[]}},read:k=>E[k]&&shard(E[k]),...over});
 const full=search(idx(),'A','Z');
 ok(full.status==='fixture-shortest'&&full.provisionalCost===6,'off-corridor route wins over cost 16 corridor');
 const missing=idx();delete missing.incidence.C;
 const m=search(missing,'A','Z');ok(m.status==='search-incomplete'&&m.reason==='missing-incidence','missing incidence cannot prove shortest');
 const unknown=search(idx({complete:false}),'A','Z');ok(unknown.reason==='unproved-directory','directory coverage unknown');
 const one=search(idx(),'A','Z',{maxShards:1});ok(one.status==='search-incomplete'&&one.reason==='shard-cap','shard cap');
 ok(search(idx(),'A','Z',{maxStates:1}).reason==='state-cap','state cap');
 ok(search(idx(),'A','Z',{maxEdges:1}).reason==='edge-cap','edge cap');
 ok(search(idx(),'A','Z',{maxBytes:99}).reason==='byte-cap','byte cap');
 let cancelled=false;const cancelIndex=idx({read:k=>{cancelled=true;return shard(E[k]);}});
 ok(search(cancelIndex,'A','Z',{active:()=>!cancelled}).reason==='cancelled','cancel after fetch');
 ok(search(idx(),'A','Z',{active:()=>false}).reason==='cancelled','cancel before fetch');
 let time=0;ok(search(idx({read:k=>{time=10;return shard(E[k]);}}),'A','Z',{clock:()=>time,deadline:10}).reason==='deadline','deadline after fetch');
 ok(search(idx({read:k=>shard(E[k],'different')}),'A','Z').reason==='missing-or-stale-shard','mixed snapshot rejected');
 ok(search(idx({read:k=>k==='off'?undefined:shard(E[k])}),'A','Z').reason==='missing-or-stale-shard','missing shard rejected');
 const conflict=idx({read:k=>shard(k==='off'?[...E.off,edge('w1:0:0','A','B',9)]:E[k])});
 ok(search(conflict,'A','Z').reason==='conflicting-edge','conflicting duplicate edge rejected');
 const identical=idx({read:k=>shard(k==='off'?[...E.off,E.corr[0]]:E[k])});
 ok(search(identical,'A','Z').provisionalCost===6,'identical duplicate edge dedup');
 ok(search(idx(),'A','unreachable').status==='fixture-no-path','exhaustive complete fixture only');
 const disconnected=idx();delete disconnected.incidence.D;
 ok(search(disconnected,'A','unreachable').status==='search-incomplete','incomplete is not no path');
 ok(!segmentHitsCell([0.5,2],[2,0.5],0,0),'bbox overlap without segment intersection');
 ok(segmentHitsCell([0.5,2],[0.5,-1],0,0),'crosses without interior vertex');
 ok(segmentHitsCell([0,0],[0,1],0,0),'closed boundary retained');
 ok(!segmentHitsCell([1.1,0.5],[1.1,1.5],0,0),'parallel outside');
 const negative=idx({read:k=>shard(k==='corr'?[edge('bad','A','B',-1)]:E[k])});
 ok(search(negative,'A','Z').reason==='bad-edge','negative edge invalid');
 const direct=idx({read:k=>shard(k==='corr'?[edge('direct','A','Z',16)]:E[k])});
 const capped=search(direct,'A','Z',{maxStates:1});
 ok(capped.status==='search-incomplete'&&capped.provisionalCost===16,'incumbent under cap not a shortest proof');
 return n;
}
if(typeof module!=='undefined'&&require.main===module){
 const assert=require('node:assert/strict');
 console.log('PORTAL_DESIGN_FIXTURE_PASS',runChecks((v,msg)=>assert.ok(v,msg)));
}
