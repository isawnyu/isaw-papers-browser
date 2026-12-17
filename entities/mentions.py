"""Every mention of one entry in entities.js, with its context.
Usage: python3 entities/mentions.py people|places|events <entry id> [article,article,...]"""
import json,sys
def load(p):
    s=open(p).read(); return json.loads(s[s.index('{'):s.rindex('}')+1])
E=load('entities.js'); D=load('data.js')
T={}
for a in D['articles']:
    for i,u in enumerate(a['units']): T[f"{a['id']}.{i}"]=u[3]
    T[f"{a['id']}.title"]=a['title']
kind,eid=sys.argv[1],sys.argv[2]; arts=set(sys.argv[3].split(',')) if len(sys.argv)>3 else None
i=[k for k,x in enumerate(E[kind]) if x['id']==eid][0]
for uid,ms in E['mentions'][kind].items():
    if arts and uid.rsplit('.',1)[0] not in arts: continue
    for m in ms:
        if m[0]==i: print(f"{uid:9} {m[3]}% [{T[uid][m[1]:m[2]]}] …{T[uid][max(0,m[1]-70):m[2]+50]}…".replace('\n',' '))
