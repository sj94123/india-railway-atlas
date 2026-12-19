'use strict';
// Synthetic fixture-only state-expanded design follow-up. No railway data or production integration.
// Scope: tiny independently supplied inventory, finite forbidden edge sequences <=3, fixed gauge,
// trusted fixture attachments, fake transport with resolved iterator cleanup. Not a production parser,
// complete restriction implementation, or hard network/deadline/heap bound. A hung iterator is not solved.
async function runChecks(assert) {
  let count=0;
  const ok=(v,msg)=>{assert(v,msg);count++};
  // Fixture model: finite forbidden sequences of at most three directed edges,
  // a fixed gauge per search state, explicit attachment identities.
  const edge=(id,from,to,cost,gauges=['BG'])=>({id,from,to,cost,gauges});
  const fixture=(edges,nodes,forbidden=[])=>{
    const inventory=new Map(edges.map(e=>[e.id,e]));
    const incidence=new Map(nodes.map(n=>[n,edges.filter(e=>e.from===n).map(e=>e.id)]));
    return {inventory,incidence,nodes:new Set(nodes),forbidden};
  };
  const same=(a,b)=>a.length===b.length&&a.every((x,i)=>x===b[i]);
  const allowed=(f,history,e,gauge)=>e.gauges.includes(gauge)&&!f.forbidden.some(seq=>same([...history,e.id].slice(-seq.length),seq));
  const attachment=(f,a)=>a&&a.verified===true&&f.nodes.has(a.node)&&typeof a.id==='string'&&a.id.length>0;
  function witness(f,start,goal,route){
    if(!attachment(f,start)||!attachment(f,goal)||!start.gauges.includes(route.gauge)||!goal.gauges.includes(route.gauge))return false;
    let node=start.node,h=[],cost=0;
    for(const id of route.path){const e=f.inventory.get(id);if(!e||e.from!==node||!allowed(f,h,e,route.gauge))return false;node=e.to;h=[...h,id].slice(-2);cost+=e.cost;}
    return node===goal.node&&cost===route.cost;
  }
  function search(f,start,goal,maxStates=64){
    let best=null,expanded=0;
    const incomplete=reason=>({status:'incomplete',reason,incumbent:best});
    if(!attachment(f,start)||!attachment(f,goal))return incomplete('attachment');
    const q=[],dist=new Map();
    function offer(s){const k=JSON.stringify([s.node,s.gauge,s.h]);if(s.cost<(dist.get(k)??Infinity)){dist.set(k,s.cost);q.push({...s,k});}}
    for(const gauge of start.gauges)offer({node:start.node,gauge,h:[],cost:0,path:[]});
    while(q.length){
      q.sort((a,b)=>a.cost-b.cost);
      const s=q.shift();if(s.cost!==dist.get(s.k))continue;
      if(best&&s.cost>=best.cost)return witness(f,start,goal,best)?{status:'shortest-fixture',...best}:incomplete('witness');
      if(expanded++>=maxStates)return incomplete('cap');
      // Independently supplied canonical inventory vs listed outgoing IDs.
      const expected=[...f.inventory.values()].filter(e=>e.from===s.node).map(e=>e.id).sort();
      const observed=f.incidence.get(s.node);
      if(!Array.isArray(observed)||!same(expected,[...observed].sort()))return incomplete('incidence');
      if(s.node===goal.node&&goal.gauges.includes(s.gauge)){
        best={gauge:s.gauge,path:s.path,cost:s.cost};continue;
      }
      for(const id of observed){
        const e=f.inventory.get(id);
        if(!allowed(f,s.h,e,s.gauge))continue;
        const path=[...s.path,id],cost=s.cost+e.cost;
        if(e.to===goal.node&&goal.gauges.includes(s.gauge)&&(!best||cost<best.cost))best={gauge:s.gauge,path,cost};
        offer({node:e.to,gauge:s.gauge,h:[...s.h,id].slice(-2),cost,path});
      }
    }
    return best?(witness(f,start,goal,best)?{status:'shortest-fixture',...best}:incomplete('witness')):{status:'no-path-fixture'};
  }
  const a=(node,gauges=['BG'])=>({id:'fixture-'+node,node,gauges,verified:true});
  const incoming=fixture([edge('cheap','A','X',1),edge('alternate','A','X',3),edge('exit','X','Z',1)],['A','X','Z'],[['cheap','exit']]);
  const r=search(incoming,a('A'),a('Z'));
  ok(r.status==='shortest-fixture'&&r.cost===4&&same(r.path,['alternate','exit']),'incoming edge is state, not node only');
  ok(witness(incoming,a('A'),a('Z'),r),'witness replay');
  ok(!witness(incoming,a('A'),a('Z'),{gauge:'BG',path:['cheap','exit'],cost:2}),'forbidden witness');
  ok(!witness(incoming,a('A'),a('Z'),{...r,cost:3}),'wrong scalar cost');
  ok(!witness(incoming,a('A'),a('Z'),{...r,path:['exit','alternate']}),'discontinuous witness');
  const via=fixture([edge('cheap','A','X',1),edge('alternate','A','X',4),edge('via','X','Y',1),edge('exit','Y','Z',1)],['A','X','Y','Z'],[['cheap','via','exit']]);
  const v=search(via,a('A'),a('Z'));
  ok(v.status==='shortest-fixture'&&v.cost===6&&same(v.path,['alternate','via','exit']),'via-way history survives identical incoming edge');
  const gauges=fixture([edge('bg','A','X',1,['BG']),edge('mg','A','X',4,['MG']),edge('mg-exit','X','Z',1,['MG'])],['A','X','Z']);
  const g=search(gauges,a('A',['BG','MG']),a('Z',['MG']));
  ok(g.status==='shortest-fixture'&&g.gauge==='MG'&&g.cost===5,'gauge state retained');
  ok(search(gauges,a('A'),a('Z',['MG'])).status==='no-path-fixture','no implicit gauge switch');
  const broken=fixture([edge('direct','A','Z',10),edge('spur','A','C',1),edge('hidden','C','Z',1)],['A','C','Z']);
  broken.incidence.set('C',[]);
  const b=search(broken,a('A'),a('Z'));
  ok(b.status==='incomplete'&&b.reason==='incidence'&&b.incumbent.cost===10,'inventory mismatch despite incumbent');
  broken.incidence.set('C',['hidden','hidden']);
  ok(search(broken,a('A'),a('Z')).reason==='incidence','duplicate incidence rejected');
  broken.incidence.set('C',['hidden','direct']);
  ok(search(broken,a('A'),a('Z')).reason==='incidence','foreign incidence rejected');
  ok(search(incoming,{...a('A'),verified:false},a('A')).reason==='attachment','invalid start=goal');
  ok(search(incoming,a('A'),a('missing')).reason==='attachment','unknown goal identity');
  ok(search(incoming,a('A'),{...a('Z'),id:''}).reason==='attachment','missing goal attachment ID');
  ok(search(incoming,a('A'),a('A')).cost===0,'verified same attachment');
  ok(search(incoming,a('A'),a('Z'),1).status==='incomplete','state cap');
  // Fake asynchronous transport: each received chunk is already allocated by the
  // transport. Bound retained accumulation, not the transport's internal memory.
  async function readBounded(source,lease,current,max){
    const retained=[];let bytes=0,stale=()=>current()!==lease;
    const iterator=source[Symbol.asyncIterator]();
    try{
      while(true){
        if(stale())return {status:'stale',bytes};
        const item=await iterator.next();
        if(stale())return {status:'stale',bytes};
        if(item.done)return {status:'ok',bytes,retained};
        const chunk=item.value;
        if(!(chunk instanceof Uint8Array)||chunk.byteLength>max-bytes)return {status:'cap',bytes};
        retained.push(chunk);bytes+=chunk.byteLength;
      }
    }finally{if(iterator.return)await iterator.return();}
  }
  async function* chunks(...sizes){for(const n of sizes)yield new Uint8Array(n);}
  let lease={snapshot:'one',request:1};
  const cap=await readBounded(chunks(3,6),lease,()=>lease,8);
  ok(cap.status==='cap'&&cap.bytes===3&&!cap.retained,'reject chunk before accumulation');
  const exact=await readBounded(chunks(3,5),lease,()=>lease,8);
  ok(exact.status==='ok'&&exact.bytes===8,'exact cap accepted');
  let release,closed=0;
  function delayed(){return { [Symbol.asyncIterator](){return {next:()=>new Promise(resolve=>{release=resolve}),return:async()=>{closed++;return {done:true}}};}};}
  const old=lease,pending=readBounded(delayed(),old,()=>lease,8);
  lease={snapshot:'one',request:2};release({done:false,value:new Uint8Array(4)});
  const cancelled=await pending;
  ok(cancelled.status==='stale'&&cancelled.bytes===0&&closed===1,'late response after request cancel is discarded');
  const old2=lease,pending2=readBounded(delayed(),old2,()=>lease,8);
  lease={snapshot:'two',request:2};release({done:false,value:new Uint8Array(4)});
  const switched=await pending2;
  ok(switched.status==='stale'&&switched.bytes===0&&closed===2,'late response after snapshot switch discarded');
  return count;
}
if(require.main===module){runChecks((v,m)=>require('node:assert/strict').ok(v,m)).then(n=>console.log('PORTAL_STATEFUL_FIXTURE_PASS',n)).catch(e=>{console.error(e);process.exitCode=1;});}
