"""Possible splits in entities.js: entries of one kind whose labels match once accents, "the", -os/-us,
k/c and plural "periods"/"ages" are ignored, with each entry's description and, per article, its first mention.
Usage: python3 entities/review_splits.py people|places|events [normalised name ...]"""
import json,collections,unicodedata,re,sys,csv,gzip
def load(p):
    s=open(p).read(); return json.loads(s[s.index('{'):s.rindex('}')+1])
E=load('entities.js'); D=load('data.js')
T={}
for a in D['articles']:
    for i,u in enumerate(a['units']): T[f"{a['id']}.{i}"]=u[3]
    T[f"{a['id']}.title"]=a['title']
def norm(s):
    s=unicodedata.normalize('NFKD',s.lower()); s=''.join(c for c in s if not unicodedata.combining(c))
    s=re.sub(r"^the ","",s); s=re.sub(r"[^a-z0-9 ]","",s)
    s=re.sub(r"os\b","us",s); s=re.sub(r"(period|age|dynasty)s\b",r"\1",s); s=s.replace("k","c")
    return s.strip()
want=sys.argv[1]; only=set(sys.argv[2:])
x=E[want]
byent=collections.defaultdict(lambda: collections.defaultdict(list))
for uid,ms in E['mentions'][want].items():
    for m in ms: byent[m[0]][uid.rsplit('.',1)[0]].append((uid,m))
g=collections.defaultdict(list)
for i,e in enumerate(x): g[norm(e['label'])].append(i)
for n,l in sorted(g.items()):
    if len(l)<2 or (only and n not in only): continue
    print('#####',n)
    for i in l:
        e=x[i]; print('  ==',e['id'],e['label'],'|',(e.get('title') or ''),'|',(e.get('description') or e.get('desc') or '')[:80])
        for art,lst in sorted(byent[i].items()):
            uid,m=lst[0]; t=T[uid]
            print(f"     {art} ({len(lst)}) {m[3]}% …{t[max(0,m[1]-80):m[2]+60]}…".replace('\n',' '))
