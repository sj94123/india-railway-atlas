/* REVIEW ONLY. No automatic entry point, no live requests on import.
 * Exact candidate 161908b2346985774caebe7f9bec53f12935f782.
 * Lead + explicit owner approval required before any live HTTP or deployment.
 * Metadata callback must independently obtain fresh Vercel deployment and production alias
 * records before AND after; it must not echo expected values or rely on HTML headers.
 * No authentication, cookies, redirects, proxy, retry or production requests.
 * Offline fixture execution exercises verification logic, not actual Node HTTPS/OS deadline.
 */
'use strict';
const fs=require('node:fs'), path=require('node:path'), crypto=require('node:crypto');
const cp=require('node:child_process'), https=require('node:https');
const {performance}=require('node:perf_hooks');
const CANDIDATE='161908b2346985774caebe7f9bec53f12935f782';
const TREE='87e192057d81ce2a599ff9da6fa63e2714680266';
const PROJECT='prj_hVwipuwnHoPHvePE9DD8p0SflJ9J';
const CORE=['index.html','topology.js','data/manifest.json','data/stations.json','data/station-audit.json'];
const LIMITS=Object.freeze({bytes:65000000,requests:324,ms:180000,perRequestMs:15000});
function must(x,m){if(!x)throw Error(m)}
function metadata(expected,actual){
  must(actual&&actual.id===expected.id&&actual.origin===expected.origin&&actual.sha===expected.sha&&actual.ref===expected.ref&&actual.project===expected.project&&actual.state==="READY"&&actual.target===null,"deployment identity/state mismatch");
  must(JSON.stringify(actual.productionAliases)===JSON.stringify(expected.productionAliases),"production alias mismatch");
}
async function verify({expected,inventory,core,readMetadata,request,digest,now,limits}){
  must(/^https:\/\/india-railway-atlas-[a-z0-9]+-strata-7e6b\.vercel\.app$/.test(expected.origin),"not unique preview host");
  must(/^dpl_[A-Za-z0-9]+$/.test(expected.id),"invalid deployment ID");
  must(new Set(inventory.map(x=>x.path)).size===inventory.length,"duplicate inventory path");
  const byPath=new Map(inventory.map(x=>[x.path,x]));
  for(const x of inventory)must(/^(?:index\.html|topology\.js|data\/(?:[0-9]+_[0-9]+|manifest|overview|stations|station-audit)\.json)$/.test(x.path)&&Number.isSafeInteger(x.size)&&x.size>0&&/^[a-f0-9]{64}$/.test(x.hash),"invalid inventory");
  const sequence=[...core,...inventory.map(x=>x.path),...core];
  must(core.every(p=>byPath.has(p))&&new Set(core).size===core.length,"invalid core list");
  must(sequence.length<=limits.requests&&sequence.reduce((n,p)=>n+byPath.get(p).size,0)<=limits.bytes,"preflight budget exceeded");
  let count=0,bytes=0;const end=now()+limits.ms;
  const check=()=>must(now()<end,"deadline exceeded");
  check();metadata(expected,await readMetadata("before"));check();
  for(const path of sequence){
    check();must(++count<=limits.requests,"request cap");
    const x=byPath.get(path),url=expected.origin+"/"+path;
    const res=await request(url,Math.min(end,now()+limits.perRequestMs));
    try{
      check();must(res.url===url,"wrong response origin/path");must(res.status===200,"non-200 or redirect");
      must(!res.encoding||res.encoding.toLowerCase()==="identity","compressed response");
      must(!res.location,"unexpected redirect location");
      const mime=String(res.mime||"").split(";")[0].trim().toLowerCase();
      const allowed=path.endsWith(".json")?["application/json"]:path.endsWith(".html")?["text/html"]:["application/javascript","text/javascript"];
      must(allowed.includes(mime),"wrong MIME");
      if(res.length!==undefined)must(/^\d+$/.test(String(res.length))&&Number(res.length)===x.size,"wrong content length");
      const h=digest();let fileBytes=0;
      for await(const chunk of res.body){
        check();must(chunk instanceof Uint8Array,"non-byte chunk");bytes+=chunk.byteLength;fileBytes+=chunk.byteLength;
        must(bytes<=limits.bytes&&fileBytes<=x.size,"body byte cap exceeded");h.update(chunk);
      }
      check();must(fileBytes===x.size&&h.finish()===x.hash,"file size/hash mismatch");
    }finally{res.close();}
  }
  metadata(expected,await readMetadata("after"));check();
  return {requests:count,identityBytes:bytes,files:inventory.length,elapsedWithinLimit:true};
}
function checkoutInventory(root){
  root=fs.realpathSync(root);
  const git=(...args)=>cp.execFileSync('git',['-C',root,...args],{encoding:'utf8',timeout:15000,maxBuffer:2000000});
  must(git('rev-parse','--show-toplevel').trim()===root,'not checkout root');
  must(git('rev-parse','HEAD').trim()===CANDIDATE&&git('rev-parse','HEAD^{tree}').trim()===TREE,'wrong checkout');
  must(git('status','--porcelain=v1','--untracked-files=all','--ignored').trim()==='','dirty checkout');
  const entries=git('ls-tree','-rlz',CANDIDATE).split('\0').filter(Boolean);
  must(entries.length===387,'unexpected tree count');
  const all=entries.map(s=>{const m=/^(100644) blob ([a-f0-9]{40}) +([0-9]+)\t(.+)$/.exec(s);must(m,'unexpected tree mode/type');return {blob:m[2],size:Number(m[3]),path:m[4]}});
  const selected=all.filter(x=>x.path==='index.html'||x.path==='topology.js'||x.path.startsWith('data/'));
  must(selected.length===314&&selected.reduce((s,x)=>s+x.size,0)===55230921,'inventory count/bytes mismatch');
  const out=selected.map(x=>{
    must(/^(?:index\.html|topology\.js|data\/(?:[0-9]+_[0-9]+|manifest|overview|stations|station-audit)\.json)$/.test(x.path),'unexpected path');
    const p=path.join(root,x.path);must(fs.realpathSync(p)===p&&fs.lstatSync(p).isFile(),'nonregular local file');
    const b=fs.readFileSync(p);must(b.length===x.size,'local size mismatch');
    must(crypto.createHash('sha1').update('blob '+b.length+'\0').update(b).digest('hex')===x.blob,'local git blob mismatch');
    return {...x,hash:crypto.createHash('sha256').update(b).digest('hex')};
  });
  const cells=JSON.parse(fs.readFileSync(path.join(root,'data/manifest.json'),'utf8')).cells;
  must(Array.isArray(cells)&&cells.length===308&&new Set(cells).size===308&&cells.every(c=>typeof c==='string'&&/^\d+_\d+$/.test(c)),'invalid manifest cells');
  const wanted=[...CORE,'data/overview.json',...cells.map(c=>'data/'+c+'.json')].sort();
  must(JSON.stringify(out.map(x=>x.path).sort())===JSON.stringify(wanted),'manifest/tree mismatch');
  must(git('status','--porcelain=v1','--untracked-files=all','--ignored').trim()===''&&git('rev-parse','HEAD').trim()===CANDIDATE,'checkout changed');
  return out;
}
function sha256(){const h=crypto.createHash('sha256');return {update:b=>h.update(b),finish:()=>h.digest('hex')}}
function httpsRequest(url,end){
  return new Promise((resolve,reject)=>{
    const ms=Math.floor(end-performance.now());if(ms<=0)return reject(Error('request deadline'));
    let timer;const req=https.get(url,{agent:false,headers:{'Accept-Encoding':'identity','Cache-Control':'no-cache'},rejectUnauthorized:true},res=>{
      try{
        for(const name of ['content-length','content-type','content-encoding','location']){
          let n=0;for(let i=0;i<res.rawHeaders.length;i+=2)if(res.rawHeaders[i].toLowerCase()===name)n++;
          must(n<=1,'duplicate critical header');
        }
        resolve({url,status:res.statusCode,mime:res.headers['content-type'],encoding:res.headers['content-encoding'],length:res.headers['content-length'],location:res.headers.location,body:res,close(){clearTimeout(timer);res.destroy();req.destroy()}});
      }catch(e){clearTimeout(timer);res.destroy();req.destroy();reject(e)}
    });
    timer=setTimeout(()=>req.destroy(Error('request absolute deadline')),ms);
    req.once('error',e=>{clearTimeout(timer);reject(e)});
  });
}
/* Future integration only: independently trusted readMetadata must be bounded and fresh.
 * Expected record must be taken from the separately approved create-deployment response.
 * For a live run use an independent process supervisor with a hard wall-clock kill bound
 * covering checkout, metadata and network. Event-loop timers alone are not hard bounds.
 * Body cap is observed identity-body bytes, NOT TLS/header/buffer or Vercel billed usage.
 * Abort can receive one transport chunk beyond cap before detection; no oversized bytes
 * are retained or hashed. No automatic retry. Budget margin must cover wire overhead.
 * Overview is checked once (12,684,104 bytes); repeating it twice would exceed cap.
 * Core repeated before/after: 2,449,240 bytes each; 60,129,401 bytes total / 324 GETs.
 * All 314 bytes/hash records must be retained as evidence outside the clean checkout.
 */
async function reviewedLiveIntegration({root,expected,readMetadata}){
  must(expected.sha===CANDIDATE&&expected.ref==='dev-existing-data-p0'&&expected.project===PROJECT,'wrong candidate binding');
  const expectedAliases=[
    ['india-railway-atlas-git-main-strata-7e6b.vercel.app','dpl_G5Mpi7KtjAYuEQJuQrh8c3tafhm3'],
    ['india-railway-atlas-strata-7e6b.vercel.app','dpl_G5Mpi7KtjAYuEQJuQrh8c3tafhm3'],
    ['india-railway-atlas.vercel.app','dpl_G5Mpi7KtjAYuEQJuQrh8c3tafhm3']];
  must(JSON.stringify(expected.productionAliases)===JSON.stringify(expectedAliases),'wrong baseline aliases');
  const inventory=checkoutInventory(root);
  const result=await verify({expected,inventory,core:CORE,readMetadata,request:httpsRequest,digest:sha256,now:()=>performance.now(),limits:LIMITS});
  return {...result,inventory,expected};
}
module.exports={verify,checkoutInventory,reviewedLiveIntegration};
// Offline assertions below are review evidence, not a runnable automatic entry point.

/* Offline model checks executed in isolated JS before commit: valid complete pass; wrong host; redirect; stale SHA; missing tile; oversized body; deadline; wrong digest; wrong MIME; gzip; short body; alias drift; budget too small; non-preview target; traversal allowlist; duplicate path. The digest fixture is a fake; Node SHA256/HTTPS, checkout, metadata adapter, deadline/transport cancellation and real deployment not executed. */
