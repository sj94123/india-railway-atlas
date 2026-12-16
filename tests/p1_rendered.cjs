'use strict';
const assert=require('node:assert/strict');
const {way}=require('./topology_family1.cjs');
// Synthetic rows only. Exercise the real map renderer and popup, not a reimplementation of symbol().
const specs=[
 ['tagged-one',{tracks:'1'},1,'#253e55',null,/OSM tagged: 1 .*not officially verified/],
 ['tagged-two',{tracks:'2'},2,'#253e55',null,/OSM tagged: 2 .*not officially verified/],
 ['tagged-three',{tracks:'3'},3,'#253e55',null,/OSM tagged: 3 .*not officially verified/],
 ['tagged-four',{tracks:'4'},4,'#253e55',null,/OSM tagged: 4 .*not officially verified/],
 ['missing',{},1,'#738494',null,/Unknown count; one mapped alignment is not proof of single track/],
 ['invalid',{tracks:'2;3'},1,'#738494',null,/Unknown count; invalid source tracks tag/],
 ['construction',{construction:'rail',tracks:'3'},1,'#d43b23','8 5',/Mapped construction; not counted as operational.*not an operational count/],
 ['proposed',{proposed:'rail',tracks:'2'},1,'#8d42a1','2 6',/Mapped proposed alignment; not counted as operational/],
 ['inactive',{disused:'yes',tracks:'2'},1,'#8a8a8a',null,/Mapped inactive alignment; not counted as operational/],
 ['conflict',{disused:'yes',proposed:'rail',tracks:'3'},1,'#8a8a8a',null,/Unresolved lifecycle; not counted as operational/]
];
const fixtures=specs.map(([name,tags],i)=>({name,row:way(9100+i,[[91000+i*2,22.7,75.85],[91001+i*2,22.7,75.86]],{name,...tags})}));
async function checkP1Rendered(p){
 const result=await p.evaluate(async fixtures=>{
  const saved={data,selected,mode:$('mode').value};
  const inspect=()=>{
   const paths=local.getLayers().filter(l=>l instanceof L.Polyline&&l.options.opacity>0);
   const hit=local.getLayers().filter(l=>l instanceof L.Polyline&&l.options.opacity===0);
   return {count:paths.length,colors:paths.map(l=>l.options.color),dashes:paths.map(l=>l.options.dashArray??null),distinct:new Set(paths.map(l=>JSON.stringify(l.getLatLngs().map(q=>[q.lat,q.lng])))).size,registered:paths.every(l=>map.hasLayer(l)&&l._renderer instanceof L.Canvas&&l._renderer._layers[L.stamp(l)]===l),hits:hit.length,legend:$('key').textContent};
  };
  try{
   selected=null;$('mode').value='status';const out=[];
   for(const f of fixtures){data=[f.row];render();await new Promise(requestAnimationFrame);await new Promise(requestAnimationFrame);const rendered=inspect();showSegment(f.row,f.row.geometry.map(q=>[q.lat,q.lon]));const popupText=document.querySelector('.leaflet-popup-content')?.textContent??'';map.closePopup();out.push({name:f.name,rendered,popupText});}
   // Two close, distinct unmapped-count alignments: one stroke each, never a tagged double count.
   const first=fixtures[4].row,second={...first,id:9991,tags:{...first.tags,name:'Nearby synthetic'},geometry:first.geometry.map((q,i)=>({...q,nodeId:String(99910+i),lat:q.lat+.00012}))};
   data=[first,second];render();await new Promise(requestAnimationFrame);const parallel=inspect(),descriptions=data.map(trackDescription);
   return {out,parallel,descriptions};
  }finally{map.closePopup();data=saved.data;selected=saved.selected;$('mode').value=saved.mode;render();}
 },fixtures);
 assert.equal(result.out.length,specs.length);
 for(const [i,x] of result.out.entries()){
  const [name,,count,color,dash,popup]=specs[i];assert.equal(x.name,name);assert.equal(x.rendered.count,count,name);assert.equal(x.rendered.hits,1,name);assert.equal(x.rendered.registered,true,name);assert.equal(x.rendered.distinct,count,name);assert.deepEqual(x.rendered.colors,Array(count).fill(color));assert.deepEqual(x.rendered.dashes,Array(count).fill(dash));assert.match(x.popupText,/Mapped railway segment/);assert.match(x.popupText,popup,name);assert.match(x.rendered.legend,/OSM tags are not official counts/);
 }
 assert.equal(result.parallel.count,2);assert.equal(result.parallel.hits,2);assert.equal(result.parallel.registered,true);assert.equal(result.parallel.distinct,2);assert.deepEqual(result.parallel.colors,['#276c68','#276c68']);for(const desc of result.descriptions){assert.match(desc,/Unknown count/);assert.match(desc,/viewport-local geometry inference, not a track count/);assert.doesNotMatch(desc,/OSM tagged: 2/);}
 console.log('PASS P1 actual canvas layer registration, stroke offsets, lifecycle, legend and popup evidence (synthetic fixture)');
}
module.exports={checkP1Rendered};
