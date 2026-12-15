import json, sys, datetime as D
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
R = sys.argv[1]
BLUE, ORANGE, AQUA, T1, T2, GRID = "#257de0", "#f47230", "#00b894", "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": GRID, "axes.labelcolor": T2, "xtick.color": T2,
                     "ytick.color": T2, "text.color": T1, "axes.spines.top": False, "axes.spines.right": False})
P = lambda s: D.datetime.fromisoformat(s)

# 5. SRX4100 RE busy time series with test windows
S = json.load(open(f"{R}/srx4100_re_busy_series.json"))["srx4100"]
t0 = P("2026-12-14T21:50:00")
mins = lambda d: (d - t0).total_seconds() / 60
pts = [(mins(P(t)), v) for t, v in S]
fig, ax = plt.subplots(figsize=(11, 4.4), dpi=150)
W = [("Baseline\n(load, no UI)", "2026-12-14T22:05:00", "2026-12-14T22:55:00"),
     ("A", "2026-12-14T23:36:58", "2026-12-14T23:47:17"), ("B", "2026-12-14T23:47:38", "2026-12-14T23:57:26"),
     ("C", "2026-12-15T00:00:20", "2026-12-15T00:10:10"), ("E", "2026-12-15T00:10:42", "2026-12-15T00:20:33"),
     ("F (paused)", "2026-12-15T00:40:00", "2026-12-15T01:20:00"), ("D", "2026-12-15T02:06:50", "2026-12-15T02:16:50")]
for i, (n, a, b) in enumerate(W):
    ax.axvspan(mins(P(a)), mins(P(b)), color="#f1f1f1" if i % 2 else "#f7f7f7", lw=0)
    ax.text((mins(P(a)) + mins(P(b))) / 2, 99, n, ha="center", va="top", fontsize=8.5, color=T2)
# break the line across the sampler gap (01:21-01:23)
seg, segs, prev = [], [], None
for x, y in pts:
    if prev is not None and x - prev > 1:
        segs.append(seg); seg = []
    seg.append((x, y)); prev = x
segs.append(seg)
for s in segs:
    ax.plot([p[0] for p in s], [p[1] for p in s], color=AQUA, lw=0.9, solid_capstyle="round")
ax.axhline(27 + 15, color=T2, lw=1, ls=(0, (4, 3)))
ax.text(mins(P("2026-12-14T22:57:00")), 43.5, "baseline 27 % + 15-point budget", fontsize=8.5, color=T2)
ax.axhline(90, color=T2, lw=1, ls=(0, (1, 2)))
ax.text(mins(P("2026-12-14T22:57:00")), 91.5, "abort: 90 % for > 60 s", fontsize=8.5, color=T2)
ax.set_ylim(0, 100); ax.set_xlim(0, mins(P("2026-12-15T02:22:00")))
ticks = [mins(t0 + D.timedelta(minutes=m)) for m in range(10, 275, 30)]
ax.set_xticks(ticks)
ax.set_xticklabels([(t0 + D.timedelta(minutes=t)).strftime("%H:%M") for t in ticks])
ax.set_ylabel("RE busy, % (100 − idle)"); ax.set_xlabel("UTC, 14–15 Dec 2026 (5 s samples)")
ax.yaxis.grid(True, color=GRID, lw=0.8); ax.set_axisbelow(True)
ax.set_title("Routing-engine busy, SRX4100 (dev9), 370–480 generated flows", loc="left", fontsize=11, color=T1)
fig.tight_layout(); fig.savefig(f"{R}/fig5-srx4100-re-busy.png"); plt.close(fig)

# 6. Added RE busy over each platform's own baseline, per test
tests = ["A\nSessions table", "B\nZone pairs", "C\nPair detail", "D\nTwo windows", "E\nDevice filter"]
series = [("vSRX direct1, dev9", BLUE, [48, 48, 48, 47, 41]),
          ("vSRX direct2, dev8", ORANGE, [46, 48, 48, None, None]),
          ("SRX4100, dev9", AQUA, [37, 31, 33.5, 44.5, 20])]
fig, ax = plt.subplots(figsize=(10, 4.4), dpi=150)
w = 0.26
for j, (lab, c, vals) in enumerate(series):
    for i, v in enumerate(vals):
        x = i + (j - 1) * w
        if v is None:
            ax.text(x, 1.5, "not run", ha="center", va="bottom", fontsize=7.5, color=T2, rotation=90)
            continue
        ax.bar(x, v, width=w - 0.03, color=c, edgecolor="white", linewidth=2,
               label=lab if i == 0 else None, zorder=3)
        ax.text(x, v + 1, f"{v:g}", ha="center", va="bottom", fontsize=8, color=T1)
ax.axhline(15, color=T2, lw=1, ls=(0, (4, 3)), zorder=4, label="B1 budget, +15 points (SRX4100)")
ax.set_xticks(range(len(tests))); ax.set_xticklabels(tests, fontsize=9)
ax.set_ylim(0, 60); ax.set_ylabel("Added RE busy, points over\nthe node's own baseline median")
ax.yaxis.grid(True, color=GRID, lw=0.8); ax.set_axisbelow(True)
ax.legend(loc="upper left", bbox_to_anchor=(0, 1.02), ncol=4, frameon=False, fontsize=9)
ax.set_title("Added RE busy per test, all platforms and builds", loc="left", fontsize=11, color=T1, pad=22)
fig.tight_layout(); fig.savefig(f"{R}/fig6-added-busy.png"); plt.close(fig)
print("ok")
