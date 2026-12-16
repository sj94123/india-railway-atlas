'use strict';
// Fixture-only network policy. Use real pinned Leaflet, not a mock rendering API.
// Local atlas/data handlers are untouched; external map services never contacted.
const path=require('node:path');
const fs=require('node:fs');
const assert=require('node:assert/strict');
const transparent=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNgYAAAAAMAASsJTYQAAAAASUVORK5CYII=','base64');
function policy(url,origin,leafletDir){
 const u=new URL(url);
 if(u.origin===origin)return {kind:'local'};
 if(u.protocol==='https:'&&u.hostname==='unpkg.com'&&u.pathname.startsWith('/leaflet@1.9.4/dist/')){
  const file=u.pathname.slice('/leaflet@1.9.4/dist/'.length);
  if(['leaflet.js','leaflet.css','images/marker-icon.png','images/marker-icon-2x.png','images/marker-shadow.png','images/layers.png','images/layers-2x.png'].includes(file))return {kind:'asset',file:path.join(leafletDir,file),contentType:file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':'image/png'};
 }
 if(u.protocol==='https:'&&['basemaps.cartocdn.com','tile.openstreetmap.org'].includes(u.hostname)&&/\/(?:light_all\/)?\d+\/\d+\/\d+\.png$/.test(u.pathname))return {kind:'tile'};
 return {kind:'blocked'};
}
async function fixtureNetwork(page){
 if(process.env.ATLAS_FIXTURE_ONLY!=='1')return;
 const origin=new URL(process.env.ATLAS_URL).origin;
 const expectedOrigin=process.env.P1_EXPECT_WRONG_ID==='1'?'http://127.0.0.1:8081':'http://127.0.0.1:8080';
 assert.equal(origin,expectedOrigin,'fixture-only tests must use the exact assigned loopback origin');
 const leafletDir=path.dirname(require.resolve('leaflet/dist/leaflet.js'));
 assert.equal(require('leaflet/package.json').version,'1.9.4');
 await page.route('**/*',async r=>{
  const action=policy(r.request().url(),origin,leafletDir);
  if(action.kind==='local')return r.fallback();
  if(action.kind==='asset')return r.fulfill({status:200,contentType:action.contentType,body:fs.readFileSync(action.file)});
  if(action.kind==='tile')return r.fulfill({status:200,contentType:'image/png',body:transparent});
  return r.abort('blockedbyclient');
 });
}
module.exports={fixtureNetwork,policy};
