// Synthetic engine checks only; not production acceptance.
const fs=require('node:fs'),vm=require('node:vm');const context={window:{}};vm.runInNewContext(fs.readFileSync(require('node:path').join(__dirname,'../topology.js'),'utf8'),context);
const {explicitClaims}=require('./fixture_binding.cjs');
async function check(T){
 const p=(id,lat,lon,vertexIndex)=>({nodeId:String(id),lat,lon,vertexIndex});
 const w=(id,geometry,tags={})=>({id,run:0,geometry,tags:{railway:'rail',gauge:'1676',...tags}});
 const main=w(1,[p(11,22.1,75.1,0),p(13,22.1,75.109,1),p(12,22.1,75.11,2)],{network:'IR'}),other=w(2,[p(21,22.1001,75.1,0),p(22,22.1001,75.105,1)]),metro=w(3,[p(31,22.10005,75.1,0),p(32,22.10005,75.11,1)],{network:'Metro'}),narrow=w(4,[p(41,22.10005,75.1,0),p(42,22.10005,75.11,1)],{gauge:'1000'});
 const a={id:'station-a',osm_type:'way',lat:22.10005,lon:75.101,tags:{gauge:'1676'}},b={id:13,osm_type:'node',lat:22.1,lon:75.109,tags:{gauge:'1676',network:'IR'}},m=explicitClaims({topologySchemaVersion:2,restrictionEvidenceVersion:1,fixture:true,generated:'2026-01-01',cells:['22_75'],inputEvidence:{filteredInputSha256:'b'.repeat(64)}},[main,other,metro,narrow],[[b,'13']]);
 const fetch=async()=>[main,other,metro,narrow],c=await T.loadAnchorChoices(m,a,b,fetch);
 if(c.status!=='ok'||c.choices[0].status!=='attachment-unresolved'||c.choices[0].candidates.length!==2)throw Error('candidate exclusion '+JSON.stringify(c));
 const good=c.choices[0].candidates.find(x=>x.selection.edgeId==='1:0:0').selection,bad=c.choices[0].candidates.find(x=>x.selection.edgeId==='2:0:0').selection;
 const go=(selections,manifest=m,x=a,y=b,f=fetch)=>T.loadRoute(manifest,x,y,f,{selections});
 const results=[await go([]),await go([good]),await go([null,good],m,b,a),await go([bad]),await go([good],{...m,generated:'2026-01-02'}),await go([good],m,{...a,tags:{gauge:'1000'}}),await go([{...good,t:0.4}]),await go([good],m,a,b,async()=>[other,metro,narrow]),await T.loadAnchorChoices(m,a,b,fetch,{active:()=>false}),await T.loadRoute(m,a,b,fetch,{selections:[good],active:()=>false})];
 const expected=['attachment-unresolved','ok','ok','no-path','selected-anchor-invalid','selected-anchor-invalid','selected-anchor-invalid','selected-anchor-invalid','cancelled','cancelled'],status=results.map(x=>x.status);
 if(results.some((x,i)=>x.status!==expected[i])||results[1].attachments?.[0].selectedEdgeId!=='1:0:0'||Math.abs(results[1].km-results[2].km)>1e-9||!(results[1].km>.7&&results[1].km<1))throw Error('regression mismatch '+JSON.stringify(status));
 const stale={...m};delete stale.restrictionEvidenceVersion;let fetched=0;const reject=await T.loadRoute(stale,a,b,async()=>{fetched++;return [main,other,metro,narrow];});if(reject.status!=='restriction-evidence-unverified'||fetched!==0)throw Error('unmarked loader must fail before fetching');
 return {status,km:results[1].km,reverse:results[2].km};
}
check(context.window.AtlasTopology).then(console.log).catch(e=>{console.error(e);process.exitCode=1});
