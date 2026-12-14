// Historical, compact OSM-derived regression, NOT a complete snapshot or official track-count oracle.
// OSM contributors (ODbL), via Geofabrik. Do not feed these partial edges into routing.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict'),crypto=require('node:crypto'),{execFileSync}=require('node:child_process');
const provenance={
 artifactId:16661993277, archiveSha256:'d5b535ab407cf4bba4a3a019de55c0573525b5ae7a549b33933fd25aafd09455',
 bindingSha256:'64da1bd9c394c1ac14f938ef4d91860a926fff35d314578d8a313cfd650bf61b',
 source:'https://download.geofabrik.de/asia/india-261211.osm.pbf',
 sourceSha256:'fbd21e8861de6493c272eda37e4c0d821321c1af4477b86201468cdede283b1e',
 replication:'2026-12-11T21:21:20Z', stagedCommit:'e34e145a015b074c03fdc745c3bcda95c163e0fe',
 baseline:'7a6e8504d40702ac2afa7b52cb787f3681dac608', members:317, tiles:308, uniqueWays:67917, railWays:61008, explicitTrackTags:4
};
// Selected raw tag fields only; null means absent. All rows railway=rail, gauge=1676, usage=main, run=0.
// [way id, source tile, tracks, name, operator, two original consecutive vertices].
// Vertex pairs nearest to lead pilot points for untagged ways, first pair for tagged ways.
const rows=[
[372940394,"14_77.json",null,null,null,[[200,"6070034131",14.124887,77.603978],[201,"6070034130",14.123238,77.604029]]],
[729313520,"19_72.json","2","Mumbai - Delhi Railway",null,[[0,"5498811431",19.998413,72.741497],[1,"30520518",20.000161,72.740999]]],
[224232645,"20_72.json","2","Mumbai - Delhi Railway",null,[[0,"5578045385",20.078385,72.732275],[1,"6665578574",20.080261,72.733352]]],
[678892650,"20_72.json","2","Mumbai - Delhi Railway",null,[[0,"5764019868",20.027563,72.73317],[1,"7984488124",20.028942,72.732779]]],
[807549767,"20_72.json","2","Mumbai - Delhi Railway",null,[[0,"30520514",20.178285,72.810189],[1,"13948463663",20.177668,72.809705]]],
[207743509,"23_79.json",null,"Bina - Katni railway",null,[[2,"2179932438",23.847303,79.37524],[3,"2179932437",23.846191,79.37767]]],
[207759673,"23_79.json",null,"Bina - Katni railway",null,[[7,"2180086742",23.846632,79.376188],[8,"2180086749",23.847198,79.374828]]],
[207590770,"24_74.json",null,null,null,[[9,"6524049250",24.318329,74.946775],[10,"1422068212",24.315313,74.94879]]],
[933771131,"25_79.json",null,null,null,[[97,"6251365384",25.307733,79.792955],[98,"6251365748",25.307738,79.797933]]],
[69755487,"25_81.json",null,"Howrah - Delhi Railway",null,[[4,"7947213649",25.288613,81.951535],[5,"7955901703",25.275876,81.972074]]],
[610020876,"25_81.json",null,"Howrah - Delhi Railway",null,[[14,"7726913646",25.281819,81.962414],[15,"7947213650",25.288578,81.951507]]],
[810060843,"25_81.json",null,"Eastern Dedicated Freight Corridor","DFCCIL",[[9,"7573427288",25.304022,81.926326],[10,"7573427289",25.268464,81.98366]]],
[828144785,"25_81.json",null,"Eastern Dedicated Freight Corridor","DFCCIL",[[97,"7731260913",25.268427,81.983632],[98,"7731260914",25.303985,81.926297]]],
[491971267,"27_81.json",null,"Lucknow–Gorakhpur line",null,[[6,"4840594448",27.143558,81.872578],[7,"4840594449",27.142688,81.87904]]],
[492215493,"27_81.json",null,"Lucknow–Gorakhpur line",null,[[7,"4842660934",27.142639,81.879033],[8,"4842660935",27.143509,81.872571]]],
[97246730,"9_76.json",null,null,null,[[21,"707728473",9.539971,76.320917],[22,"5847857938",9.541587,76.320836]]]
];
// Lead screening points, not an independently validated track count or exhaustive nearby-way list.
// https://github.com/sj94123/india-railway-atlas/issues/1#issuecomment-7684676897
const pilot=[
 ['PKD–MKJ',14.124076,77.604003,[372940394],2],
 ['HKL–MLG',24.315944,74.948368,[207590770],2],
 ['MBA–KLAR',25.307737,79.796799,[933771131],2],
 ['DMO–ANA',23.847231,79.375397,[207743509,207759673],3],
 ['GDK–CLJ',27.143231,81.874637,[491971267,492215493],3],
 ['KCN–BEP',25.288374,81.951921,[69755487,610020876,810060843,828144785],3],
 ['MAKM–ALLP',9.541211,76.320855,[97246730],1]
];
// Historical reference lower bounds from lead's Year Book 2024-25 pp69/71, as of 2025-03-31;
// single control as of PIB 2026-06-08 PRID 2270368. Not current commissioning verification.
// https://rb.indianrailways.gov.in/public/cms/pdf/reports/Indian_Railways_Annual_Statistical_Statements%2C_2024-25_%28Bilingual%29/Indian_Railways_Year_Book%2C_2024-25_%28English%29/2026/06/1782386987161INDIAN_RAILWAYS_YEAR_BOOK%2C_2024-25_ENGLISH.pdf
// https://www.pib.gov.in/PressReleasePage.aspx?PRID=2270368
const tags=([id,tile,tracks,name,operator])=>({railway:'rail',gauge:'1676',usage:'main',...(tracks===null?{}:{tracks}),...(name===null?{}:{name}),...(operator===null?{}:{operator})});
const context={window:{}};vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../topology.js'),'utf8'),context);
context.AtlasTopology=context.window.AtlasTopology;
const html=fs.readFileSync(path.join(__dirname,'../index.html'),'utf8');
const a=html.indexOf('function taggedTrackCount('),b=html.indexOf('let displayOffsets=',a);
assert(a>=0&&b>a,'classification policy anchors missing');
vm.runInNewContext(html.slice(a,b)+';this.policy={taggedTrackCount,parallelCompatible,trackDescription};',context);
const policy=context.policy,byId=new Map(rows.map(row=>[row[0],row]));
assert.equal(byId.size,16);assert.equal(rows.filter(row=>row[2]==='2').length,4);
for(const row of rows){
 const t=tags(row),expected=row[2]===null?null:2;
 assert.equal(policy.taggedTrackCount(t),expected,'source tag '+row[0]);
 const description=policy.trackDescription({id:row[0],run:0,tags:t});
 assert(description.includes(expected===null?'Unknown count; one mapped alignment is not proof of single track':'OSM tagged: 2 (source tag, not officially verified)'),description);
 assert.equal(row[5][1][0],row[5][0][0]+1);
}
for(const id of [69755487,610020876])for(const freight of [810060843,828144785]){
 assert.equal(policy.parallelCompatible(tags(byId.get(id)),tags(byId.get(freight))),false,'do not combine DFC with separate railway');
}
for(const [corridor,y,x,ids,lowerBound] of pilot)for(const id of ids)assert(byId.has(id),corridor+' missing source record');
// Optional original archive verification. No network, no extraction, no uploads.
if(process.argv[2]){
 const zip=process.argv[2],hash=x=>crypto.createHash('sha256').update(x).digest('hex');
 assert.equal(hash(fs.readFileSync(zip)),provenance.archiveSha256);
 const member=name=>execFileSync('unzip',['-p',zip,name],{maxBuffer:32*1024*1024});
 const raw=member('candidate-binding.json');assert.equal(hash(raw),provenance.bindingSha256);
 const binding=JSON.parse(raw);
 assert.equal(binding.candidateCommit,provenance.stagedCommit);assert.equal(binding.baselineCommit,provenance.baseline);
 assert.equal(binding.source.sha256,provenance.sourceSha256);assert.equal(binding.source.replicationTimestamp,provenance.replication);
 const cache=new Map();
 for(const row of rows){
  const [id,tile,tracks,name,operator,vertices]=row;
  if(!cache.has(tile)){
   const bytes=member('snapshot/'+tile),bound=binding.files['snapshot/'+tile];
   assert.equal(bytes.length,bound.bytes);assert.equal(hash(bytes),bound.sha256);
   cache.set(tile,JSON.parse(bytes));
  }
  const way=cache.get(tile).find(w=>w.id===id&&w.run===0);assert(way,'source way '+id);
  for(const k of ['railway','gauge','usage','tracks','name','operator'])assert.equal(way.tags[k],tags(row)[k],id+' '+k);
  for(const [index,nodeId,lat,lon] of vertices)assert(way.geometry.some(p=>p.vertexIndex===index&&p.nodeId===nodeId&&p.lat===lat&&p.lon===lon),'source vertex '+id+':'+index);
 }
 console.log('Original ZIP and retained source rows matched (not full nationwide replay)');
}
console.log('Historical #51 compact track regression passed: 16 source records, 4 tagged double, 12 unknown, DFC separated; no current/official count or routing acceptance.');
