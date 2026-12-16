'use strict';
const {main,stations,way,a,b,c,d,graphManifest}=require('./topology_family1.cjs');
function sectionCaseFixtures(){
 const point={lat:22.7,lon:75.855},bypass=way(91,[a,d],{network:'IR'}),otherRun=way(10,[[901,22.7,75.85],[902,22.7,75.86]],{},3),ambiguous={id:'osm-way-9',osm_type:'way',lat:a[1],lon:a[2],tags:{railway:'station'}};
 const fixture=(rows,ss=stations,clicked=main[0])=>({rows,ss,clicked,manifest:graphManifest(rows,ss)});
 return {point,cases:{bypass:fixture([...main,bypass,way(92,[b,a],{network:'IR'})]),run:fixture([...main,otherRun]),gauge:fixture([...main.slice(0,2),way(12,[c,d],{gauge:'1000',network:'IR'})]),dead:fixture([main[0],main[2]]),ambiguous:fixture([...main,otherRun],[ambiguous,stations[1]]),missing:fixture(main,stations,otherRun)}};
}
function expansionFixtures(){
 const keys=Array.from({length:9},(_,i)=>'22_'+(75+i));
 const build=(rows,cells,tiles)=>({manifest:{...graphManifest(rows),cells},tiles});
 // Preserve deliberately malformed old transport stress separately from coherent indexing.
 const old=build(main,keys,Object.fromEntries(keys.map(k=>[k,k==='22_75'?[main[0]]:k==='22_83'?main.slice(1):[]])));
 const x=[8101,22.7,83.1],y=[8102,22.71,83.1];
 const rows=[way(810,[a,x],{network:'IR'}),way(811,[x,y],{network:'IR'}),way(812,[y,d],{network:'IR'})];
 // Both complete long runs belong to every cell; the connecting way is only in 22_83.
 const coherent=build(rows,keys,Object.fromEntries(keys.map(k=>[k,k==='22_83'?rows:[rows[0],rows[2]]])));
 const capRows=[main[0],main[2]],capCells=Array.from({length:60},(_,i)=>'22_'+(75+i));
 const capped=build(capRows,capCells,Object.fromEntries(capCells.map(k=>[k,k==='22_75'?capRows:[]])));
 return {old,coherent,capped,stations,oldRows:main,expected:[[22.7,75.85],[22.7,83.1],[22.71,83.1],[22.71,75.88]]};
}
module.exports={sectionCaseFixtures,expansionFixtures};
