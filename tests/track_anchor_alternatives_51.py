import hashlib, heapq, json, math, re, sys, zipfile
from collections import defaultdict

CASES = [
 ('CHOK','KJT',960296252,632358105,'6583095871','4031319612'),
 ('BBN','BYX',9033471098,9161309392,'9163612296','9176414216'),
 ('MNE','SHC',7629244950,7629243507,'806482981','806483015'),
 ('KCN','BEP',1262186748,8999686415,'1262186748','1262190192'),
]

def digest(b): return hashlib.sha256(b).hexdigest()
def eligible(t):
 return (t.get('railway')=='rail' and t.get('service') in (None,'no')
  and t.get('gauge') in (None,'1676')
  and not any(t.get(k) not in (None,'no','false','0') for k in ('construction','proposed','disused','abandoned','razed','demolished'))
  and not re.search(r'dedicated freight corridor|dfccil|\b[ew]dfc\b',' '.join(str(t.get(k,'')) for k in ('name','operator','network','description')),re.I))

def route(g,a,b):
 d={a:0}; q=[(0,a)]; prev={}
 while q:
  length,n=heapq.heappop(q)
  if length!=d[n]:continue
  if n==b:
   edges=[]
   while n!=a:
    p,edge=prev[n];edges.append(edge);n=p
   return length,edges[::-1]
  for m,(w,edge) in sorted(g[n].items()):
   if length+w<d.get(m,math.inf):
    d[m]=length+w;prev[m]=(n,edge);heapq.heappush(q,(d[m],m))
 return None,[]

def main(path):
 assert digest(open(path,'rb').read())=='d5b535ab407cf4bba4a3a019de55c0573525b5ae7a549b33933fd25aafd09455'
 with zipfile.ZipFile(path) as z:
  raw=z.read('candidate-binding.json');assert digest(raw)=='64da1bd9c394c1ac14f938ef4d91860a926fff35d314578d8a313cfd650bf61b'; binding=json.loads(raw)
  def read(name):
   name='snapshot/'+name;raw=z.read(name);m=binding['files'][name];assert len(raw)==m['bytes'] and digest(raw)==m['sha256'];return json.loads(raw)
  manifest=read('manifest.json');stations=read('stations.json');byid={s['id']:s for s in stations};ways={}
  for cell in manifest['cells']:
   for w in read(cell+'.json'):
    k=(w['id'],w['run']);assert k not in ways or ways[k]==w;ways[k]=w
  assert len(ways)==67917 and len(manifest['cells'])==308
 for a,b,aid,bid,x,y in CASES:
  A,B=byid[aid],byid[bid];assert A['tags']['ref']==a and B['tags']['ref']==b
  c=math.cos(math.radians((A['lat']+B['lat'])/2))
  def xy(p):return ((p['lon']-A['lon'])*111195*c,(p['lat']-A['lat'])*111195)
  start,end=xy(A),xy(B);lo=[min(start[i],end[i])-35000 for i in range(2)];hi=[max(start[i],end[i])+35000 for i in range(2)]
  coords={};g=defaultdict(dict)
  for w in ways.values():
   if not eligible(w['tags']):continue
   geom=w['geometry']
   for u,v in zip(geom,geom[1:]):
    p,q=xy(u),xy(v)
    if not all(max(p[i],q[i])>=lo[i] and min(p[i],q[i])<=hi[i] for i in range(2)):continue
    n,m=u['nodeId'],v['nodeId'];L=math.dist(p,q)
    if not L or n==m:continue
    for node,point in ((n,p),(m,q)):
     assert node not in coords or coords[node]==point;coords[node]=point
    for i,j,U,V in ((n,m,u,v),(m,n,v,u)):
     edge=(w['id'],w['run'],U['vertexIndex'],V['vertexIndex'],i,j)
     if (L,edge)<g[i].get(j,(math.inf,())):g[i][j]=(L,edge)
  nearest=[min(coords,key=lambda n:(math.dist(coords[n],p),n)) for p in (start,end)]
  N,_=route(g,*nearest);length,edges=route(g,x,y);assert edges and length is not None
  offsets=[round(math.dist(coords[n],p),2) for n,p in ((x,start),(y,end))];assert max(offsets)<=500
  # Ordered inclusive original vertex ranges; every edge can be reconstructed without guessing.
  ranges=[]
  for way,run,u,v,n,m in edges:
   if ranges and ranges[-1][:2]==[way,run] and ranges[-1][3]==u and ranges[-1][5]==n and (ranges[-1][3]-ranges[-1][2])*(v-u)>0:
    ranges[-1][3]=v;ranges[-1][5]=m
   else:ranges.append([way,run,u,v,n,m])
  # Nearby station nodes are evidence for review, not proof of a stop or attachment.
  pathnodes=[edges[0][4]]+[e[5] for e in edges];nearby=[]
  for s in stations:
   if s['id'] in (aid,bid) or not s['tags'].get('ref'):continue
   p=xy(s)
   if not all(lo[i]<=p[i]<=hi[i] for i in range(2)):continue
   dist,index=min((math.dist(p,coords[n]),i) for i,n in enumerate(pathnodes))
   if dist<=300:nearby.append([index,s['tags']['ref'],s['id'],round(dist,1)])
  print(json.dumps({'pair':a+'-'+b,'stationIds':[aid,bid],'nearest':nearest,'nearestM':None if N is None else round(N,2),'alternative':[x,y],'offsetM':offsets,'routeM':round(length,2),'edgeCount':len(edges),'edgeSha256':digest(json.dumps(edges,separators=(',',':')).encode()),'ranges':ranges,'nearbyStationVertices':sorted(nearby)},separators=(',',':')))
if __name__=='__main__':main(sys.argv[1])
