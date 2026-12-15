"""Synthetic PBF only. No actual railway claims, stage, network downloads or writes to data/."""
import copy,hashlib,json,pathlib,subprocess,sys,tempfile,unittest
import osmium
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'scripts')]
from filter_railway import filter_candidate
from topology_snapshot import validate
from raw_stop_incidence import scan_raw_ways,checked_incidence,routing_incidence
from association_claims import station_claims
from restriction_parity import compare_source_filter,resource_binding,verify_resource_binding

def sha(b):return hashlib.sha256(b).hexdigest()
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
TAGS={'railway':'rail','gauge':'1676','oneway':'-1','maxspeed:forward':'80','foot':'no','access:conditional':'no @ (Mo-Fr 08:00-10:00)','train:backward':'yes'}
class RestrictionsPBF(unittest.TestCase):
    def test_actual_source_filter_extract_reconcile_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=pathlib.Path(tmp);raw=p/'raw.osm.pbf';source=p/'source.osm.pbf';filtered=p/'rail.osm.pbf';out=p/'snapshot'
            def write_raw(path,tags=TAGS,nodes=(1,2,3)):
                with osmium.SimpleWriter(str(path)) as w:
                    for n in range(1,7):
                        t={'railway':'station','name':'Synthetic endpoint '+str(n),'ref':'FIX'+str(n)} if n in (1,3) else {'public_transport':'stop_position','train':'yes'} if n==2 else {}
                        w.add_node(osmium.osm.mutable.Node(id=n,version=1,location=(77+n*.001,22),tags=t))
                    for i,ns,t in [(101,nodes,tags),(102,(3,4),{'disused:railway':'rail'}),(103,(5,6),{'highway':'residential'})]:
                        w.add_way(osmium.osm.mutable.Way(id=i,version=1,nodes=list(ns),tags=t))
                    w.add_relation(osmium.osm.mutable.Relation(id=701,version=1,tags={'type':'public_transport','public_transport':'stop_area','train':'yes'},members=[('n',1,'station'),('n',2,'stop')]))
            write_raw(raw)
            subprocess.run(['osmium','cat',str(raw),'-o',str(source),'--output-header=osmosis_replication_timestamp=2020-01-02T03:04:05Z'],check=True)
            before=sha(source.read_bytes())
            e=filter_candidate(source,filtered,p/'filter.json',before,fixture=True)
            self.assertEqual(e['upstream']['sha256'],before);self.assertEqual(e['filtered']['sha256'],sha(filtered.read_bytes()))
            subprocess.run([sys.executable,str(ROOT/'scripts/extract.py'),str(filtered),'--topology-v2','--fixture','--output',str(out)],check=True,cwd=ROOT)
            read=lambda n:json.loads((out/n).read_text())
            m=read('manifest.json');self.assertIs(m['fixture'],True);self.assertEqual(m['restrictionEvidenceVersion'],1)
            rows=[w for cell in m['cells'] for w in read(cell+'.json')]
            main=[w for w in rows if w['id']==101];self.assertTrue(main)
            for w in main:
                self.assertEqual(w['tags'],TAGS);self.assertEqual([v['nodeId'] for v in w['geometry']],['1','2','3']);self.assertEqual([v['vertexIndex'] for v in w['geometry']],[0,1,2])
            audit=read('way-audit.json');self.assertEqual(set(audit),{'101','102'})
            expected={'101':[TAGS,[1,2,3]],'102':[{'disused:railway':'rail'},[3,4]]}
            expected_hash=sha(canonical({k:sha(canonical(v)) for k,v in expected.items()}))
            parity=compare_source_filter(source,filtered,audit)
            self.assertEqual(parity,{'version':1,'graphWays':2,'acquiredAndGraphWays':2,'rawWaySetSha256':expected_hash})
            for i,t,ns in [(1,{k:v for k,v in TAGS.items() if k!='oneway'},(1,2,3)),(2,TAGS,(3,2,1))]:
                altered=p/('altered'+str(i)+'.osm.pbf');write_raw(altered,t,ns)
                with self.assertRaisesRegex(ValueError,'parity mismatch'):compare_source_filter(source,altered,audit)
            ss=read('stations.json');claims=station_claims(e,ss,read('station-audit.json'))
            self.assertEqual(claims['counts'],{'explicit-claim-pending-incidence':1})
            inventory=e['stopAreaInventory'];raw_report=scan_raw_ways(source,inventory);inc=routing_incidence(raw_report,claims)
            self.assertEqual(len(inc['nodes']['2']),1);r=inc['nodes']['2'][0]
            self.assertEqual((r['wayId'],r['nodeIndex'],str(r['previousNode']),str(r['nextNode'])),(101,1,'1','3'));self.assertEqual(r['tags'],TAGS)
            result=checked_incidence(raw_report,inventory,claims,ss,audit,rows)
            self.assertEqual((result['rawStopOccurrences'],result['emittedStopOccurrences'],result['automaticAnchorsEstablished']),(1,1,0))
            changed=copy.deepcopy(raw_report);changed['nodes']['2'][0]['tags']['oneway']='yes'
            with self.assertRaisesRegex(ValueError,'restriction tag mismatch'):checked_incidence(changed,inventory,claims,ss,audit,rows)
            m['stationAssociationClaims']=claims;m['stationRoutingIncidence']=inc;m['rawWayParity']=parity
            (out/'manifest.json').write_text(json.dumps(m))
            overview,metrics=validate(out,allow_prototype=True,allow_fixture=True,check_overview=False,filtered_input=filtered)
            self.assertEqual(metrics['externalSourceWays']['includedWays'],2)
            (out/'overview.json').write_text(json.dumps(overview))
            m.update(resource_binding(out,m));(out/'manifest.json').write_text(json.dumps(m))
            names=['stations.json','overview.json']+[c+'.json' for c in m['cells']];hashes={n:sha((out/n).read_bytes()) for n in names}
            self.assertEqual(m['restrictionResourceHashes'],hashes);self.assertEqual(m['restrictionResourceSetSha256'],sha(canonical(hashes)));verify_resource_binding(out,m)
            # Alter every copy, then rebind so digest failure cannot hide independent source mismatch.
            for c in m['cells']:
                cell=out/(c+'.json');rs=json.loads(cell.read_text())
                for w in rs:
                    if w['id']==101:w['tags']['oneway']='yes'
                cell.write_text(json.dumps(rs))
            with self.assertRaisesRegex(ValueError,'binding mismatch'):verify_resource_binding(out,m)
            m.update(resource_binding(out,m));(out/'manifest.json').write_text(json.dumps(m));verify_resource_binding(out,m)
            with self.assertRaisesRegex(ValueError,'independent source way fields mismatch'):validate(out,allow_prototype=True,allow_fixture=True,check_overview=False,filtered_input=filtered)
            self.assertEqual(sha(source.read_bytes()),before);self.assertEqual(sha(filtered.read_bytes()),e['filtered']['sha256'])
if __name__=='__main__':unittest.main()
