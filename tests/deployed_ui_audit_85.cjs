'use strict';
const assert=require('node:assert/strict'), fs=require('node:fs'), path=require('node:path'), https=require('node:https'), crypto=require('node:crypto');
const {performance}=require('node:perf_hooks');
const {chromium}=require('playwright');
const root=path.resolve(process.argv[2]), origin='https://india-railway-atlas-j5yfmxmeg-strata-7e6b.vercel.app';
const fixed=['index.html','topology.js','data/manifest.json','data/stations.json','data/overview.json'];
const manifest=JSON.parse(fs.readFileSync(path.join(root,'data/manifest.json')));
assert.equal(manifest.cells.length,308);
assert.equal(manifest.restrictionEvidenceVersion,undefined);
const cells=manifest.cells.filter(k=>/^(21|22|23|24)_(74|75|76|77)$/.test(k)).map(k=>'data/'+k+'.json');
const permitted=new Set([...fixed,...cells]), cached=new Map();
let gets=0, bytes=0, browserRequests=0; const MAX_GETS=21, MAX_BYTES=24*1024*1024, MAX_BROWSER=180;
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const mime=f=>f.endsWith('.json')?'application/json':f.endsWith('.js')?'application/javascript':'text/html; charset=utf-8';
function boundedGet(f, expected) {
  assert(permitted.has(f)); assert(++gets<=MAX_GETS,'GET cap');
  assert(expected.length<=13*1024*1024,'per-resource cap');
  return new Promise((resolve,reject)=>{
    let done=false,timer; const finish=(err,b)=>{if(done)return;done=true;clearTimeout(timer);err?reject(err):resolve(b);};
    const req=https.get(origin+(f==='index.html'?'/':'/'+f),{headers:{'Accept-Encoding':'identity','User-Agent':'Atlas exact deployment audit'},agent:false},res=>{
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

async function attribution(page){
  const a=page.locator('.leaflet-control-attribution a[href="https://www.openstreetmap.org/copyright"]');
  assert.equal(await a.count(),1);assert.match(await a.innerText(),/OpenStreetMap contributors/);assert(await a.isVisible());
  assert(await a.evaluate(el=>{const r=el.getBoundingClientRect(),hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);return r.width>0&&r.height>0&&!!hit&&(hit===el||el.contains(hit));}),'visible unoccluded attribution');
}
async function liveStreet(browser){
  // Exactly one visible viewport, one Street opt-in, no routing/no cache overrides, no raw tile probes.
  // Terminate if an unexpected request burst occurs; no retries or region navigation.
  const ctx=await browser.newContext({viewport:{width:800,height:600}});
  const p=await ctx.newPage(), tileRequests=[], tileResponses=[], errors=[], violations=[];
  let n=0,stopping=false;
  function stop(reason){violations.push(reason);if(!stopping){stopping=true;void p.close().catch(()=>{});}}
  p.on('pageerror',e=>errors.push(e.message));
  p.on('request',req=>{
    const u=new URL(req.url());
    if(++n>45)stop('live request cap');
    if(u.hostname==='tile.openstreetmap.org'){
      tileRequests.push(req);
      if(tileRequests.length>20)stop('live tile cap');
      if(u.protocol!=='https:'||u.search||!/^\x2f\d+\x2f\d+\x2f\d+\.png$/.test(u.pathname))stop('unexpected tile URL');
    }else if(u.origin!==origin&&!(u.origin==='https://unpkg.com'&&u.pathname.startsWith('/leaflet@1.9.4/dist/')))stop('unexpected external request '+u.origin);
  });
  p.on('response',r=>{if(new URL(r.url()).hostname==='tile.openstreetmap.org')tileResponses.push(r);});
  try{
    const response=await p.goto(origin+'/',{waitUntil:'domcontentloaded',timeout:30000});
    assert.equal(response.status(),200);assert.equal(p.url(),origin+'/');
    await p.waitForFunction(()=>document.querySelector('#mapstatus')?.textContent.includes('All India')&&overview.getLayers().length>0,null,{timeout:45000});
    assert.equal(await p.locator('#base').inputValue(),'none');assert.equal(tileRequests.length,0);
    await attribution(p);
    assert.equal(await p.getByRole('textbox',{name:'Station name or code',exact:true}).count(),1);
    await p.locator('#base').selectOption('osm');
    await p.waitForFunction(()=>background===osm&&map.hasLayer(osm)&&!osm.isLoading()&&Object.keys(osm._tiles).length>0,null,{timeout:20000});
    assert(tileRequests.length>0);
    const statuses=tileResponses.map(r=>r.status());
    console.log('LIVE_STREET_STATUS',JSON.stringify({requests:tileRequests.length,statuses}));
    assert.equal(tileResponses.length,tileRequests.length,'all requested visible tiles must respond');
    assert(statuses.every(s=>s===200),'live Street response not successful');
    for(const request of tileRequests){const h=await request.allHeaders();assert.equal(new URL(h.referer).origin,origin,'valid browser referer');assert(h['user-agent']);}
    const rendered=await p.locator('.leaflet-tile-pane img').evaluateAll(es=>es.filter(e=>e.complete&&e.naturalWidth>0&&e.classList.contains('leaflet-tile-loaded')).length);
    assert(rendered>0,'no live rendered tile');
    await attribution(p);assert.deepEqual(errors,[]);assert.deepEqual(violations,[]);
    console.log('LIVE_STREET_PASS',JSON.stringify({rendered,requests:tileRequests.length,scope:'one ordinary Chromium viewport; no routing, native Safari not tested'}));
  }finally{console.log('LIVE_STREET_FINAL',JSON.stringify({requests:n,tiles:tileRequests.length,violations,errors}));await ctx.close();}
}

(async()=>{
  // No browser navigation until every core resource, including overview, is verified.
  for(const f of fixed)await verified(f);
  const browser=await chromium.launch({headless:true});
  console.log('BROWSER',browser.version(),'verified hosted bytes; intercepted replay, packaged Leaflet, no basemap or third-party network');
  try{
    for(const mobile of [false,true]){
      const context=await browser.newContext({viewport:mobile?{width:390,height:844}:{width:1280,height:800},isMobile:mobile,hasTouch:mobile,serviceWorkers:'block'});
      const errors=[],violations=[];let allowCells=false, tileCount=0;
      const blank=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNgYAAAAAMAASsJTYQAAAAASUVORK5CYII=','base64');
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
          if(['leaflet.js','leaflet.css','images/marker-icon.png','images/marker-icon-2x.png','images/marker-shadow.png','images/layers.png','images/layers-2x.png'].some(f=>req.url()===leaf+f)){
            const f=req.url().slice(leaf.length);await route.fulfill({status:200,contentType:f.endsWith('.js')?'application/javascript':f.endsWith('.css')?'text/css':'image/png',body:fs.readFileSync(require.resolve('leaflet/dist/'+f))});return;
          }
          // Offline replay only: count opt-in tile requests, never contact tile provider here.
          if(u.origin==='https://tile.openstreetmap.org'&&/^\/\d+\/\d+\/\d+\.png$/.test(u.pathname)&&!u.search){assert(++tileCount<=40,'replay tile cap');await route.fulfill({status:200,contentType:'image/png',body:blank});return;}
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
        const base=page.locator('#base');
        assert.equal(await base.inputValue(),'none');assert.equal(tileCount,0,'no default tiles');
        assert.deepEqual(await base.locator('option').evaluateAll(es=>es.map(e=>e.value)),['none','osm']);
        assert(await page.evaluate(()=>background===null&&!map.hasLayer(osm)));
        await attribution(page);
        if(mobile)await page.locator('#toggle').tap();
        const input=page.getByRole('textbox',{name:'Station name or code',exact:true});
        assert.equal(await input.count(),1);
        await base.selectOption('osm');
        await page.waitForFunction(()=>background===osm&&map.hasLayer(osm)&&!osm.isLoading()&&Object.keys(osm._tiles).length>0);
        assert(tileCount>0,'mock Street tiles requested');
        if(mobile)await page.locator('#toggle').tap();
        await attribution(page);
        if(mobile)await page.locator('#toggle').tap();
        await base.selectOption('none');
        assert(await page.evaluate(()=>background===null&&!map.hasLayer(osm)));
        assert.equal(await page.locator('.leaflet-tile-pane img').count(),0);
        const before=tileCount;
       await input.focus();await input.fill('INDB');await input.press('Enter');
        const item=page.locator('#results button').first();await item.waitFor({timeout:10000});assert.match(await item.innerText(),/INDB|Indore/i);
        allowCells=true;
        const t=performance.now();if(mobile)await item.tap();else await item.click();
        await page.waitForFunction(()=>document.querySelector('#mapstatus')?.textContent.includes('hosted OSM data'),null,{timeout:60000});
        const regionMs=Math.round(performance.now()-t);
        assert(await page.evaluate(()=>data.some(e=>e.geometry?.length>1)));assert.equal(tileCount,before,'no tiles after removal and region navigation');await attribution(page);
        const layout=await page.evaluate(()=>({width:innerWidth,scrollWidth:document.documentElement.scrollWidth, map:document.querySelector('#map').getBoundingClientRect().width,toolName:document.querySelector('#toggle').textContent.trim(),searchLabel:document.querySelector('#q').getAttribute('aria-label')||document.querySelector('#q').labels?.length||null,focus:document.activeElement?.id||null}));
        assert(layout.map>0&&layout.scrollWidth<=layout.width+1);assert(layout.toolName);
        if(mobile)await page.locator('#toggle').tap();
        await page.locator('#tapMode').selectOption('segment');assert.equal(await page.locator('#tapMode').inputValue(),'segment');
        await page.locator('#tapMode').selectOption('section');assert.equal(await page.locator('#tapMode').inputValue(),'section');
        assert.deepEqual(errors,[]);assert.deepEqual(violations,[]);
        console.log('PREVIEW_UI',JSON.stringify({mobile,overviewMs,regionMs,layout,scope:'intercepted verified served bytes; keyboard station search, simulated touch if mobile, selection mode control only; intercepted tile regression; not native Safari, not live basemap, not section routing, not end-to-end hosted latency'}));
      }finally{await context.close();}
    }
    await liveStreet(browser);
  }finally{await browser.close();console.log('CAPS',JSON.stringify({gets,bytes,browserRequests}));}
})().catch(e=>{console.error('PREVIEW_AUDIT_FAILED',e.message);process.exitCode=1;});
