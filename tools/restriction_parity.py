"""Candidate-only raw way parity and snapshot resource binding; no publishing."""
import hashlib,json,re
from pathlib import Path

def canonical(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')

def digest_bytes(data):
    return hashlib.sha256(data).hexdigest()

def way_hash(way):
    # Full raw tag map and ordered original node IDs, not the extractor projection.
    return digest_bytes(canonical([dict(way.tags),[int(n.ref) for n in way.nodes]]))

def acquired(way):
    t=dict(way.tags)
    return t.get('railway') in {'rail','narrow_gauge','construction','proposed','disused','abandoned'} or any(k in t for k in ('construction:railway','proposed:railway','disused:railway','abandoned:railway'))

def inventory(ways, required):
    result={}
    for way in ways:
        ident=str(way.id)
        if not acquired(way) and ident not in required:continue
        if ident in result:raise ValueError('duplicate raw way '+ident)
        result[ident]=way_hash(way)
    return result

def reconcile(before,after,required):
    if before!=after:raise ValueError('upstream/filter way tag or ordered-node parity mismatch')
    if not set(required)<=set(before):raise ValueError('graph way missing from upstream/filter evidence')
    return {'version':1,'acquiredAndGraphWays':len(before),'graphWays':len(required),'rawWaySetSha256':digest_bytes(canonical(before))}

def scan(path,required):
    import osmium
    result={}
    class Handler(osmium.SimpleHandler):
        def way(self,w):
            key=str(w.id)
            if acquired(w) or key in required:
                if key in result:raise ValueError('duplicate raw way '+key)
                result[key]=way_hash(w)
    Handler().apply_file(str(path),locations=False)
    return result

def compare_source_filter(source,filtered,required):
    required=set(required)
    return reconcile(scan(source,required),scan(filtered,required),required)

def resource_binding(root,manifest):
    root=Path(root)
    paths=['stations.json','overview.json']+[k+'.json' for k in manifest['cells']]
    if len(paths)!=len(set(paths)) or any(not re.fullmatch(r'(?:stations|overview|-?\d+_-?\d+)\.json',p) for p in paths):raise ValueError('invalid snapshot resource names')
    hashes={p:digest_bytes((root/p).read_bytes()) for p in paths}
    return {'restrictionResourceHashes':hashes,'restrictionResourceSetSha256':digest_bytes(canonical(hashes))}

def verify_resource_binding(root,manifest):
    expected=resource_binding(root,manifest)
    if any(manifest.get(k)!=v for k,v in expected.items()):raise ValueError('restriction resource binding mismatch')
    return expected
