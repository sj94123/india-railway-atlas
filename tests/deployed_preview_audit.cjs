'use strict';
const assert=require('node:assert/strict'), fs=require('node:fs'), path=require('node:path'), https=require('node:https'), crypto=require('node:crypto');
const {performance}=require('node:perf_hooks');
const {chromium}=require('playwright');
const root=path.resolve(process.argv[2]), origin='https://india-railway-atlas-nupkt2q1h-strata-7e6b.vercel.app';
const fixed=['index.html','topology.js','data/manifest.json','data/stations.json','data/overview.json'];
const manifest=JSON.parse(fs.readFileSync(path.join(root,'data/manifest.json')));
assert.equal(manifest.cells.length,308);
assert.equal(manifest.restrictionEvidenceVersion,undefined);
const cells=manifest.cells.filter(k=>/^(21|22|23|24)_(74|75|76|77)$/.test(k)).map(k=>'data/'+k+'.json');
const permitted=new Set([...fixed,...cells]), cached=new Map();
let gets=0, bytes=0, browserRequests=0; const MAX_GETS=21, MAX_BYTES=24*1024*1024, MAX_BROWSER=80;
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const mime=f=>f.endsWith('.json')?'application/json':f.endsWith('.js')?'application/javascript':'text/html; charset=utf-8';
function boundedGet(f, expected) {
  assert(permitted.has(f)); assert(++gets<=MAX_GETS,'GET cap');
  assert(expected.length<=13*1024*1024,'per-resource cap');
  return new Promise((resolve,reject)=>{
    let done=false,timer; const finish=(err,b)=>{if(done)return;done=true;clearTimeout(timer);err?reject(err):resolve(b);};
    const req=https.get(origin+(f==='index.html'?'/':'/'+f),{headers:{'Accept-Encoding':'identity','Cache-Control':'no-cache'},agent:false},res=>{
      const fail=e=>{res.destroy();req.destroy();finish(e);};
      if(res.statusCode!==200||res.headers.location||!['identity',undefined].includes(res.headers['content-encoding']))return fail(Error('HTTP/status/encoding refusal '+f+' '+res.statusCode));
      const ct=String(res.headers['content-type']||'');
      if(f.endsWith('.json')&&!ct.includes('json')||f.endsWith('.js')&&!/(javascript|ecmascript)/.test(ct)||f.endsWith('.html')&&!ct.includes('text/html'))return fail(Error('Unexpected MIME '+f+' '+ct));
      const declared=res.headers['content-length'];if(declared!==undefined&&Number(declared)!==expected.length)return fail(Error('Declared length mismatch '+f));
      let n=0; const chunks=[];
      res.on('data',c=>{n+=c.length;bytes+=c.length;if(n>expected.length||bytes>MAX_BYTES)return fail(Error('Body cap '+f));chunks.push(c);});
      res.on('aborted',()=>finish(Error('Aborted '+f)));res.on('error',finish);
      res.on('end',()=>{const b=Buffer.concat(chunks);const want=sha(expected),actual=sha(b);console.log('SERVED_SHA256',f,want,actual,b.length);if(n!==expected.length||actual!==want)return finish(Error('Byte identity mismatch '+f));finish(null,b);});
    });
    timer=setTimeout(()=>{req.destroy();finish(Error('20s deadline '+f));},20000);
    req.on('error',finish);
  });
}
async function verified(f){
  if(!cached.has(f))cached.set(f,boundedGet(f,fs.readFileSync(path.join(root,f))));
  return cached.get(f);
}
(async()=>{
  // No browser navigation until every core resource, including overview, is verified.
  for(const f of fixed)await verified(f);
  const browser=await chromium.launch({headless:true});
  console.log('BROWSER',browser.version(),'verified hosted bytes; intercepted replay, packaged Leaflet, no basemap or third-party network');
  try{
    for(const mobile of [false,true]){
      const context=await browser.newContext({viewport:mobile?{width:390,height:844}:{width:1280,height:800},isMobile:mobile,hasTouch:mobile,serviceWorkers:'block'});
      const errors=[],violations=[];let allowCells=false;
      const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
      await context.route('**/*',async route=>{
        try{
          const req=route.request(),u=new URL(req.url());
          if(++browserRequests>MAX_BROWSER)throw Error('Browser request cap');
          if(req.method()!=='GET')throw Error('Non-GET');
          if(u.origin===origin){
            const f=u.pathname==='/'?'index.html':u.pathname.slice(1);
            if(f==='favicon.ico'){await route.abort();return;}
            if(u.search||u.hash||!permitted.has(f)||cells.includes(f)&&!allowCells)throw Error('Unexpected hosted resource / overview fallback '+f);
            const body=await verified(f);await route.fulfill({status:200,contentType:mime(f),body});return;
          }
          const leaf='https://unpkg.com/leaflet@1.9.4/dist/';
          if(req.url()===leaf+'leaflet.js'||req.url()===leaf+'leaflet.css'){
            const f=req.url().slice(leaf.length);await route.fulfill({status:200,contentType:f.endsWith('.js')?'application/javascript':'text/css',body:fs.readFileSync(require.resolve('leaflet/dist/'+f))});return;
          }
          // No public tile requests or other third-party fetches. Blank map base is a scoped limitation.
          if(req.resourceType()==='image'){await route.abort();return;}
          throw Error('Unexpected external request '+u.origin);
        }catch(e){violations.push(e.message);await route.abort().catch(()=>{});}
      });
      try{
        const start=performance.now();
        const response=await page.goto(origin+'/',{waitUntil:'domcontentloaded',timeout:45000});
        assert.equal(response.status(),200);assert.equal(page.url(),origin+'/');assert.equal(await page.title(),'India Railway Atlas');
        await page.waitForFunction(()=>document.querySelector('#mapstatus')?.textContent.includes('All India'),null,{timeout:90000});
        assert.deepEqual(violations,[]);const overviewMs=Math.round(performance.now()-start);
        assert(await page.evaluate(()=>overview.getLayers().length>0));
        // Switch base off before region navigation. No synthetic data substituted.
        if(mobile)await page.locator('#toggle').tap();
        await page.locator('#base').selectOption('none');
        const input=page.locator('#q');await input.focus();await input.fill('INDB');await input.press('Enter');
        const item=page.locator('#results button').first();await item.waitFor({timeout:10000});assert.match(await item.innerText(),/INDB|Indore/i);
        allowCells=true;
        const t=performance.now();if(mobile)await item.tap();else await item.click();
        await page.waitForFunction(()=>document.querySelector('#mapstatus')?.textContent.includes('hosted OSM data'),null,{timeout:60000});
        const regionMs=Math.round(performance.now()-t);
        assert(await page.evaluate(()=>data.some(e=>e.geometry?.length>1)));
        const layout=await page.evaluate(()=>({width:innerWidth,scrollWidth:document.documentElement.scrollWidth, map:document.querySelector('#map').getBoundingClientRect().width,toolName:document.querySelector('#toggle').textContent.trim(),searchLabel:document.querySelector('#q').getAttribute('aria-label')||document.querySelector('#q').labels?.length||null,focus:document.activeElement?.id||null}));
        assert(layout.map>0&&layout.scrollWidth<=layout.width+1);assert(layout.toolName);
        await page.locator('#tapMode').selectOption('segment');assert.equal(await page.locator('#tapMode').inputValue(),'segment');
        await page.locator('#tapMode').selectOption('section');assert.equal(await page.locator('#tapMode').inputValue(),'section');
        assert.deepEqual(errors,[]);assert.deepEqual(violations,[]);
        console.log('PREVIEW_UI',JSON.stringify({mobile,overviewMs,regionMs,layout,scope:'intercepted verified served bytes; keyboard station search, simulated touch if mobile, selection mode control only; not native Safari, not live basemap, not section routing, not end-to-end hosted latency'}));
      }finally{await context.close();}
    }
  }finally{await browser.close();console.log('CAPS',JSON.stringify({gets,bytes,browserRequests}));}
})().catch(e=>{console.error('PREVIEW_AUDIT_FAILED',e.message);process.exitCode=1;});
