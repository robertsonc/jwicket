import json, statistics as st, sys
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
R=sys.argv[1]
BLUE,ORANGE,T1,T2,GRID="#257de0","#f47230","#191919","#666666","#e6e6e6"
plt.rcParams.update({"font.size":10,"axes.edgecolor":GRID,"axes.labelcolor":T2,"xtick.color":T2,"ytick.color":T2,"text.color":T1,"axes.spines.top":False,"axes.spines.right":False})
def hm(t): h,m,s=map(int,t.split(":")); return h*60+m+s/60
# 1. RE busy time series
S=json.load(open(f"{R}/re_busy_series.json"))
fig,ax=plt.subplots(figsize=(10,4.2),dpi=150)
W=[("A Sessions table","05:27:10","05:37:15"),("B Zone pairs","05:38:24","05:48:24"),("C Pair detail","05:49:24","05:59:30"),("E Filtered","06:00:03","06:10:14"),("F Idle","06:10:24","06:20:24")]
for i,(n,a,b) in enumerate(W):
    ax.axvspan(hm(a),hm(b),color="#f3f3f3" if i%2 else "#fafafa",lw=0)
    ax.text((hm(a)+hm(b))/2,97,n,ha="center",va="top",fontsize=8.5,color=T2)
for node,c,lab in (("direct1",BLUE,"direct1, dev9 under test"),("direct2",ORANGE,"direct2, control (no browser)")):
    pts=[(hm(t),v) for t,v in S[node] if "05:20:00"<=t<="06:25:00"]
    ax.plot([p[0] for p in pts],[p[1] for p in pts],color=c,lw=1.6,label=lab,solid_capstyle="round")
ax.set_ylim(0,100); ax.set_xlim(hm("05:20:00"),hm("06:25:00"))
ticks=range(hm("05:20:00").__int__(),hm("06:25:00").__int__()+1,10)
ax.set_xticks(list(ticks)); ax.set_xticklabels([f"{t//60:02d}:{t%60:02d}" for t in ticks])
ax.set_ylabel("RE busy, % (100 − idle)"); ax.set_xlabel("UTC, 14 Dec 2026 (5 s samples)")
ax.yaxis.grid(True,color=GRID,lw=0.8); ax.set_axisbelow(True)
ax.legend(loc="upper left",bbox_to_anchor=(0.003,0.86),frameon=False,fontsize=9)
ax.set_title("Routing-engine busy, vSRX direct1 (dev9) vs control direct2",loc="left",fontsize=11,color=T1)
fig.tight_layout(); fig.savefig(f"{R}/fig1-re-busy.png"); plt.close(fig)
# 2. read durations per test
D={}
for line in open(f"{R}/browser_reads.txt"):
    k,v=line.strip().split(":",1); D[k]=[(float(x.split("/")[0]),float(x.split("/")[1])) for x in v.split()]
lab={"A5":"A  Sessions table\n(unfiltered, ~455 rows)","B":"B  Zone pairs matrix","C":"C  Pair detail +\ndrill-down","E":"E  Device filter\ndport 9001 (100 rows)"}
fig,ax=plt.subplots(figsize=(10,4.2),dpi=150)
for i,k in enumerate(["A5","B","C","E"]):
    d=[x[1] for x in D[k]]
    xs=[i+((j%7)-3)*0.035 for j in range(len(d))]
    ax.scatter(xs,d,s=22,color=BLUE,edgecolor="white",linewidth=0.8,zorder=3)
    m=st.median(d); ax.plot([i-0.25,i+0.25],[m,m],color=T1,lw=2,zorder=4)
    ax.text(i+0.28,m,f"median {m:.1f} s\nn={len(d)}",va="center",fontsize=8.5,color=T1)
ax.axhline(20,color=T2,lw=1,ls=(0,(4,3))); ax.text(3.45,20.3,"B1 limit 20 s (SRX4100 budget)",ha="right",fontsize=8.5,color=T2)
ax.axhline(14.2,color=T2,lw=1,ls=(0,(1,2))); ax.text(3.45,14.5,"historical SRX4100 median 14.2 s (~500 rows)",ha="right",fontsize=8.5,color=T2)
ax.set_xticks(range(4)); ax.set_xticklabels([lab[k] for k in ["A5","B","C","E"]],fontsize=9)
ax.set_ylim(0,27); ax.set_xlim(-0.5,3.6); ax.set_ylabel("Browser-measured session read, s")
ax.yaxis.grid(True,color=GRID,lw=0.8); ax.set_axisbelow(True)
ax.set_title("Session-list read duration per poll, direct1 (vSRX, dev9)",loc="left",fontsize=11)
fig.tight_layout(); fig.savefig(f"{R}/fig2-read-duration.png"); plt.close(fig)
# 3. completed-read gaps
fig,ax=plt.subplots(figsize=(10,3.6),dpi=150)
for i,k in enumerate(["A5","B","C","E"]):
    ends=[s+d for s,d in D[k]]; g=[b-a for a,b in zip(ends,ends[1:])]
    xs=[i+((j%7)-3)*0.035 for j in range(len(g))]
    ax.scatter(xs,g,s=22,color=BLUE,edgecolor="white",linewidth=0.8,zorder=3)
    m=st.median(g); ax.plot([i-0.25,i+0.25],[m,m],color=T1,lw=2,zorder=4)
    ax.text(i+0.28,m,f"median {m:.1f} s\n≈{60/m:.1f} reads/min",va="center",fontsize=8.5)
ax.axhline(5,color=T2,lw=1,ls=(0,(4,3))); ax.text(3.45,5.4,"configured 5 s polling",ha="right",fontsize=8.5,color=T2)
ax.set_xticks(range(4)); ax.set_xticklabels([lab[k].split("\n")[0] for k in ["A5","B","C","E"]],fontsize=9)
ax.set_ylim(0,32); ax.set_xlim(-0.5,3.6); ax.set_ylabel("Time between completed reads, s")
ax.yaxis.grid(True,color=GRID,lw=0.8); ax.set_axisbelow(True)
ax.set_title("Effective freshness: elapsed time between completed reads",loc="left",fontsize=11)
fig.tight_layout(); fig.savefig(f"{R}/fig3-read-gap.png"); plt.close(fig)
# 4. added RE busy vs J-Wicket process CPU
tests=["A","B","C","E","F (last 5 min)"]
mean_in=lambda a,b: st.mean(v for t,v in S["direct1"] if a<=t<=b)
base=mean_in("03:05:00","03:15:00")
busy=[mean_in(a,b)-base for _,a,b in W[:4]]+[mean_in("06:15:24","06:20:24")-base]; jw=[37.7,40.4,41.2,29.9,0]
fig,ax=plt.subplots(figsize=(10,3.6),dpi=150)
x=range(len(tests)); w=0.36
b1=ax.bar([i-w/2-0.01 for i in x],busy,w,color=BLUE,label="RE busy added over idle baseline (mean, points)")
b2=ax.bar([i+w/2+0.01 for i in x],jw,w,color=ORANGE,label="J-Wicket process CPU (median of ~30 s snapshots, %)")
for bars in (b1,b2):
    for r in bars: ax.text(r.get_x()+r.get_width()/2,r.get_height()+1,f"{r.get_height():.0f}",ha="center",fontsize=8.5)
ax.axhline(15,color=T2,lw=1,ls=(0,(4,3))); ax.text(4.45,11.5,"B1 budget +15 points (SRX4100)",ha="right",fontsize=8.5,color=T2)
ax.set_xticks(list(x)); ax.set_xticklabels(tests); ax.set_ylim(0,60)
ax.yaxis.grid(True,color=GRID,lw=0.8); ax.set_axisbelow(True); ax.legend(frameon=False,fontsize=9,loc="upper right",bbox_to_anchor=(1,1.02))
ax.set_title("Where the RE load comes from: J-Wicket's own process, not mgd (mgd ≤ 1.5 %)",loc="left",fontsize=11)
fig.tight_layout(); fig.savefig(f"{R}/fig4-cost.png"); plt.close(fig)
print("ok")
