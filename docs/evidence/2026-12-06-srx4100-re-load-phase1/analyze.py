"""Phase 1 analysis: window semantics, local figure vs CLI (B6), load-average lag."""
import json, sys, math, statistics as st
recs=[json.loads(l) for l in open(sys.argv[1])]
S=[r for r in recs if r["kind"]=="sample" and r.get("cp_time")]
pulls=[r for r in recs if r["kind"]=="pull"]
bs=[r for r in recs if r["kind"] in("burst-start","burst-end","abort","end")]
print("samples",len(S),"pulls",len(pulls), [ (r["kind"],r.get("pulls"),r.get("reason")) for r in bs])
if pulls: print("pull s: med %.2f max %.2f; sessions %s-%s"%(st.median(p["seconds"] for p in pulls),max(p["seconds"] for p in pulls),min(p["sessions"] for p in pulls),max(p["sessions"] for p in pulls)))
W={"":"5 sec","1":"1 min","2":"5 min","3":"15 min"}
# 1. XML vs CLI, per window, idle
for suf,name in W.items():
    d=[r["xml"]["cpu-idle"+suf]-r["cli"]["windows"][name]["idle"] for r in S if name in r["cli"]["windows"] and r["xml"]["cpu-idle"+suf] is not None]
    print(f"xml cpu-idle{suf or ' '} - cli {name:6}: n={len(d)} exact={sum(x==0 for x in d)} maxabs={max(map(abs,d))}")
# local busy from cp_time
t=[r["t"] for r in S]; cp=[r["cp_time"] for r in S]
def busy(i,j):
    dl=[b-a for a,b in zip(cp[i],cp[j])]; tot=sum(dl)
    return None if tot<=0 or any(x<0 for x in dl) else 100*(tot-dl[4])/tot
def back(i,secs):
    j=i
    while j>0 and t[i]-t[j]<secs: j-=1
    return j if t[i]-t[j]>=secs*0.8 else None
# instantaneous 1 s busy series for EWMA
inst=[None]+[busy(i-1,i) for i in range(1,len(S))]
def ewma(tau):
    out=[None]*len(S); v=None
    for i in range(1,len(S)):
        x=inst[i]
        if x is None: out[i]=v; continue
        dt=t[i]-t[i-1]; a=1-math.exp(-dt/tau)
        v=x if v is None else v+a*(x-v); out[i]=v
    return out
for name,secs in (("5 sec",5),("1 min",60),("5 min",300),("15 min",900)):
    cli=[(i,100-S[i]["cli"]["windows"][name]["idle"]) for i in range(len(S)) if name in S[i]["cli"]["windows"]]
    box=[(busy(back(i,secs),i)-c) for i,c in cli if back(i,secs) is not None and busy(back(i,secs),i) is not None]
    line=f"{name:6} boxcar {secs}s: "
    line+= f"n={len(box)} mean diff {st.mean(box):+.2f} maxabs {max(map(abs,box)):.1f} within5 {sum(abs(x)<=5 for x in box)}/{len(box)}" if box else "n=0"
    best=None
    for tau in (1,2,3,5,8,10,15,20,30,45,60,90,120,180,300,450,600,900):
        e=ewma(tau); diffs=[e[i]-c for i,c in cli if e[i] is not None and t[i]>3*tau]
        if len(diffs)>20:
            rms=math.sqrt(st.mean(x*x for x in diffs))
            if best is None or rms<best[1]: best=(tau,rms,max(map(abs,diffs)),sum(abs(x)<=5 for x in diffs),len(diffs))
    print(line, "| best ewma tau=%ss rms %.2f maxabs %.1f within5 %d/%d"%best if best else "")
# burst response: per window, baseline (lead mean), peak and time of peak after burst start, time to return within 2 points
b0=next((r for r in recs if r["kind"]=="burst-start"),None)
def tt(u):
    from datetime import datetime
    return datetime.fromisoformat(u).timestamp()
if b0:
    T0=tt(b0["utc"]); T1=tt(next(r for r in recs if r["kind"]=="burst-end")["utc"])
    rel=[tt(r["utc"])-T0 for r in S]
    for key,label in [("cpu-idle","xml 5 sec"),("cpu-idle1","xml 1 min"),("cpu-idle2","xml 5 min"),("cpu-idle3","xml 15 min"),("load-average-one","load 1"),("load-average-five","load 5"),("load-average-fifteen","load 15")]:
        base=[r["xml"][key] for r,x in zip(S,rel) if x<0]
        bm=st.mean(base); post=[(x,r["xml"][key]) for r,x in zip(S,rel) if x>=0]
        if key.startswith("cpu"):
            pk=min(post,key=lambda p:p[1]); back_in=next((x for x,v in post if x>pk[0] and v>=bm-2),None)
            print(f"{label:11} base {bm:5.1f} (sd {st.pstdev(base):.1f}) min {pk[1]:5.1f} at +{pk[0]:5.1f}s; back within 2 of base at +{back_in}s" )
        else:
            pk=max(post,key=lambda p:p[1]); back_in=next((x for x,v in post if x>pk[0] and v<=bm+0.1*bm),None)
            print(f"{label:11} base {bm:5.2f} max {pk[1]:5.2f} at +{pk[0]:5.1f}s; back within 10% of base at +{back_in}s")
    print("burst length %.1fs"%(T1-T0))
    lb=[busy(i-1,i) for i in range(1,len(S)) if 0<=rel[i]<=T1-T0]; lb=[x for x in lb if x is not None]
    print("local 1 s busy during burst: mean %.1f max %.1f"%(st.mean(lb),max(lb)))
c=[r for r in recs if r["kind"]=="canary"]
for cmd in ("show version","show route summary"):
    v=[r["seconds"] for r in c if r["command"]==cmd]; print(cmd, "n",len(v),"max %.2f"%max(v) if v else "", set(r["exit"] for r in c if r["command"]==cmd))
print("read s: xml %.3f cli %.3f cp %.3f (medians)"%tuple(st.median(r[k] for r in S) for k in ("xml_s","cli_s","cp_time_s")))
