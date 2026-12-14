import json, zipfile, hashlib, math, re, heapq, sys
from collections import defaultdict, Counter
# Historical screening only: no track-count inference, station ownership, or production publication.
Z='d5b535ab407cf4bba4a3a019de55c0573525b5ae7a549b33933fd25aafd09455'
# Fixed before calculating samples; holdout is reserved, NOT blind (lead previously screened these corridors).
CASES=[('CHOK','KJT',960296252,632358105,1,'pilot'),('MAKM','ALLP',1126468647,1126468260,1,'pilot'),('BBN','BYX',9033471098,9161309392,1,'holdout'),('MNE','SHC',7629244950,7629243507,1,'pilot'),('CGON','MRZA',7129320089,7123383785,2,'holdout'),('MBA','KLAR',1268156565,1268156919,2,'pilot'),('HKL','MLG',1422068276,6524098051,2,'pilot'),('PKD','MKJ',389475369,1844365243,2,'holdout'),('GDK','CLJ',4842610756,746435137,3,'pilot'),('DMO','ANA',907082996,6231743566,3,'holdout'),('KCN','BEP',1262186748,8999686415,3,'pilot')]
def sha(b):return hashlib.sha256(b).hexdigest()
def category(t):
 if t.get('railway')!='rail' or any(t.get(k) not in (None,'no','false','0') for k in ('construction','proposed','disused','abandoned','razed','demolished')):return 'lifecycle_or_nonrail'
 if t.get('service') not in (None,'no'):return 'service'
 if re.search(r'dedicated freight corridor|dfccil|\b[ew]dfc\b', ' '.join(str(t.get(k,'')) for k in ('name','operator','network','description')),re.I):return 'dfc'
 if t.get('gauge') not in (None,'1676'):return 'other_gauge'
 return 'conventional_candidate'
def shortest(g,a,b):
 q=[(0,a)];d={a:0};prev={}
 while q:
  v,n=heapq.heappop(q)
  if v!=d[n]:continue
  if n==b:
   path=[n]
   while n!=a:n=prev[n];path.append(n)
   return path[::-1],v
  for m,w in sorted(g[n].items()):
   if v+w<d.get(m,math.inf):d[m]=v+w;prev[m]=n;heapq.heappush(q,(v+w,m))
 return [],None
def benchmark(ways,stations,case):
 a,b,aid,bid,count,split=case;A,B=stations[aid],stations[bid];assert A['tags']['ref']==a and B['tags']['ref']==b
 c=math.cos(math.radians((A['lat']+B['lat'])/2));scale=111195
 def xy(p):return ((p['lon']-A['lon'])*scale*c,(p['lat']-A['lat'])*scale)
 dist=math.dist;start,end=xy(A),xy(B);chord=dist(start,end)
 lo=[min(start[i],end[i])-12000 for i in range(2)];hi=[max(start[i],end[i])+12000 for i in range(2)]
 def near(p,q):return all(max(p[i],q[i])>=lo[i] and min(p[i],q[i])<=hi[i] for i in range(2))
 g=defaultdict(dict);coords={};segments=[]
 for w in ways:
  geom=w['geometry'];t=w['tags'];cat=category(t)
  # Skip whole ways that cannot intersect the rectangular search window.
  if max(p['lat'] for p in geom)<min(A['lat'],B['lat'])-.12 or min(p['lat'] for p in geom)>max(A['lat'],B['lat'])+.12:continue
  if max(p['lon'] for p in geom)<min(A['lon'],B['lon'])-.16 or min(p['lon'] for p in geom)>max(A['lon'],B['lon'])+.16:continue
  for u,v in zip(geom,geom[1:]):
   p,q=xy(u),xy(v);length=dist(p,q)
   if not length or not near(p,q):continue
   segments.append((p,q,w,u,v,cat))
   if cat=='conventional_candidate':
    x,y=u['nodeId'],v['nodeId'];coords[x]=p;coords[y]=q;g[x][y]=min(length,g[x].get(y,math.inf));g[y][x]=min(length,g[y].get(x,math.inf))
 r={'pair':a+'–'+b,'stationIds':[aid,bid],'reference':count,'split':split,'samples':[]}
 def reject(reason):r['reason']=reason;return r
 if not coords:return reject('no conventional vertices')
 x=min(coords,key=lambda n:(dist(coords[n],start),n));y=min(coords,key=lambda n:(dist(coords[n],end),n));offsets=[dist(coords[x],start),dist(coords[y],end)];r['anchorNodes']=[x,y];r['anchorOffsetsM']=[round(v,1) for v in offsets]
 if max(offsets)>500:return reject('nearest exact vertex >500m')
 route,length=shortest(g,x,y)
 if not route:return reject('no exact-node path')
 r['routeM']=round(length,1)
 if length>1.8*chord or length<.8*chord:return reject('path/chord ratio outside 0.8–1.8')
 for f in (.25,.5,.75):
  target=f*length;progress=0
  for n,m in zip(route,route[1:]):
   p,q=coords[n],coords[m];L=dist(p,q)
   if progress+L>=target:
    t=(target-progress)/L;center=tuple(p[i]+t*(q[i]-p[i]) for i in range(2));tangent=((q[0]-p[0])/L,(q[1]-p[1])/L);break
   progress+=L
  s={'fraction':f,'lat':round(A['lat']+center[1]/scale,7),'lon':round(A['lon']+center[0]/(scale*c),7),'routeEdge':[n,m],'hits':[]}
  r['samples'].append(s)
  if min(dist(center,start),dist(center,end))<600:s['reason']='within 600m of station';continue
  for p,q,w,u,v,cat in segments:
   # Signed longitudinal positions in the local tangent frame; intersect normal at zero.
   dx,dy=tangent;pa=(p[0]-center[0])*dx+(p[1]-center[1])*dy;qa=(q[0]-center[0])*dx+(q[1]-center[1])*dy
   if pa*qa>0 or pa==qa:continue
   k=-pa/(qa-pa);ix=p[0]+k*(q[0]-p[0]);iy=p[1]+k*(q[1]-p[1]);offset=-(ix-center[0])*dy+(iy-center[1])*dx
   if abs(offset)>35:continue
   if abs(qa-pa)/dist(p,q)<math.cos(math.radians(30)):cat='nonparallel:'+cat
   s['hits'].append({'id':w['id'],'run':w['run'],'vertex':u['vertexIndex'],'offsetM':round(offset,3),'category':cat,'tracks':w['tags'].get('tracks'),'nodes':[u['nodeId'],v['nodeId']]})
  s['hits'].sort(key=lambda h:(h['category'],h['offsetM'],h['id'],h['run'],h['vertex']))
  # Cluster colocated intersections by category, NOT by track count tags; geometry != tracks.
  clusters=defaultdict(list)
  for h in s['hits']:
   cat=h['category'];o=h['offsetM']
   if not clusters[cat] or o-clusters[cat][-1]>=1:clusters[cat].append(o)
  s['crossings']={k:len(v) for k,v in clusters.items()}
  if not s['crossings'].get('conventional_candidate'):s['reason']='no parallel conventional hit'
 return r

def main():
 z=zipfile.ZipFile(sys.argv[1]);assert sha(open(sys.argv[1],'rb').read())==Z
 raw=z.read('candidate-binding.json');assert sha(raw)=='64da1bd9c394c1ac14f938ef4d91860a926fff35d314578d8a313cfd650bf61b';binding=json.loads(raw)
 def read(name):
  b=z.read('snapshot/'+name);m=binding['files']['snapshot/'+name];assert len(b)==m['bytes'] and sha(b)==m['sha256'];return json.loads(b)
 manifest=read('manifest.json');stations={s['id']:s for s in read('stations.json') if s['id'] in {i for c in CASES for i in c[2:4]}};assert len(stations)==22
 ways={}
 for cell in manifest['cells']:
  for w in read(cell+'.json'):
   k=(w['id'],w['run']);assert k not in ways or ways[k]==w;ways[k]=w
 assert len(ways)==67917 and len(manifest['cells'])==308
 results=[benchmark(ways.values(),stations,c) for c in CASES]
 print(json.dumps({'archiveSha256':Z,'candidateCommit':binding['candidateCommit'],'results':results},indent=2,ensure_ascii=False))
if __name__=='__main__':main()
