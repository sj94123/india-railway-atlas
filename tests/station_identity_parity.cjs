// Execute the actual inline UI policy, not a copied JS implementation.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const {spawnSync}=require('node:child_process');
const html=fs.readFileSync('index.html','utf8');
const start=html.indexOf('const stationIdentityCache=new WeakMap();');
const end=html.indexOf('const supplementalStations=',start);
assert.ok(start>=0&&end>start,'Missing actual UI identity policy boundaries');
// Mirror the real page's synchronous dependency order, not a copied classifier.
const dependency=html.match(/<script\s+src=["']topology\.js["']\s*><\/script>/i);
assert.ok(dependency&&dependency.index<start,'topology.js must load before inline station identity policy');
const ctx=vm.createContext({});
ctx.window=ctx;
vm.runInContext(fs.readFileSync('topology.js','utf8'),ctx,{filename:'topology.js'});
assert.equal(typeof ctx.AtlasTopology?.networkScope,'function','Actual topology.js network classifier must be available');
vm.runInContext(html.slice(start,end),ctx,{filename:'index.html:stationIdentity'});
const stations=JSON.parse(fs.readFileSync('data/stations.json','utf8'));
const manifest=JSON.parse(fs.readFileSync('data/manifest.json','utf8'));
assert.equal(stations.length,manifest.stations);
const fixtureTags=[
 {},{name:'  local  '},{'name:en':'English only'},
 {name:'स्थानीय','name:en':'English',ref:' ab '},
 {name:'same','name:en':'same',network:'IR',operator:'Mumbai Suburban Railway'},
 {network:'IR',station:'subway',ref:'AB'},
 {network:'Bangladesh Railway'},{operator:'বাংলাদেশ রেল'},
 {operator:'DFCCIL'},{station:'light_rail'},{operator:'GMRC'},
 {ref:'2',public_transport:'stop_position'},
 {ref:'AB',public_transport:'platform'},
 {'railway:ref':'AB',ref:'CD',public_transport:'platform'},
 {'railway:ref':'1?',ref:'AB'},{'railway:ref':'AB',ref:'CD'},
 {'railway:ref':'AB',ref:'ab'},{ref:'A12345678'},
 {ref:'ÅB'},{ref:'ß'},{ref:'A  B'},{ref:'A1'},{ref:'A'},
 {network:'  NORTH   CENTRAL railway '},{network:'IR',operator:'Metro'},
 {network:'Nepal Railways',operator:'IR'},
 {network:'unknown','railway:ref':'X',ref:'X'},
];
const fixtures=fixtureTags.map((tags,i)=>({id:'fixture-'+i,osm_type:'node',lat:22,lon:75,tags}));
const all=stations.concat(fixtures);
const py=spawnSync('python',['-c',[
 'import json, sys',
 'sys.path.insert(0,"scripts")',
 'from station_identity import identity',
 'out=[]',
 'for s in json.load(sys.stdin):',
 '    i=identity(s)',
 '    t=s.get("tags",{})',
 '    names=list(dict.fromkeys(x for x in [str(t.get("name:en") or "").strip(),str(t.get("name") or "").strip()] if x))',
 '    blocked=i["scope_conflict"] or i["scope"] in {"metro","other","cross_border_network"}',
 '    out.append(dict(scope=i["scope"],conflict=i["scope_conflict"],codes=i["code_candidates"],names=names,refConflict=i["ref_conflict"],blocked=blocked,refs=[dict(tag=r["tag"],raw=str(r["raw"]),value=r["normalized"],candidate=r["disposition"]=="candidate") for r in i["ref_evidence"]]))',
 'json.dump(out,sys.stdout,ensure_ascii=False)'
].join('\n')],{input:JSON.stringify(all),encoding:'utf8',maxBuffer:64*1024*1024});
assert.equal(py.status,0,py.stderr||String(py.error||'Python failed'));
const expected=JSON.parse(py.stdout);
assert.equal(expected.length,all.length);
for(let n=0;n<all.length;n++){
 const s=all[n],i=ctx.stationIdentity(s);
 const actual=JSON.parse(JSON.stringify(Object.fromEntries(Object.keys(expected[n]).map(k=>[k,i[k]]))));
 assert.deepEqual(actual,expected[n],'Policy divergence for '+s.id+' '+JSON.stringify(s.tags));
 assert.equal(ctx.stationRoutingEligible(s),!expected[n].blocked);
 if(i.scope==='unknown'&&!i.conflict)assert.match(ctx.stationEvidenceText(s),/provisional/i);
 // Search test in singleton collection avoids ranking collisions with names.
 for(const code of i.codes)assert.equal(ctx.stationSearch(code,true,[s])[0],s);
 for(const r of i.refs.filter(r=>!r.candidate)){
  const q=r.value.toLowerCase();
  if(!i.codes.some(c=>c.toLowerCase()===q)&&!i.names.some(x=>x.toLowerCase()===q))
   assert.equal(ctx.stationSearch(r.value,true,[s]).length,0,'Review-only ref became searchable as exact code: '+s.id);
 }
}
console.log('PASS JS/Python identity parity:',stations.length,'snapshot records +',fixtures.length,'edge fixtures; network conflicts, candidates, names, refs, eligibility and provisional evidence');
