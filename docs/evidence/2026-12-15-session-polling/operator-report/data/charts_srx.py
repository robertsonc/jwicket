"""fig5 and fig6. Usage: charts_srx.py DATA_DIR [FIGURE_DIR]. Busy figures are means of 5 s samples,
both window endpoints included, over the same node's own no-browser baseline mean."""
import json, sys, statistics, datetime as D
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
R = sys.argv[1]
OUT = sys.argv[2] if len(sys.argv) > 2 else R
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
base = statistics.mean(v for t, v in S if "2026-12-14T22:05:00" <= t <= "2026-12-14T22:55:00")
ax.axhline(base + 15, color=T2, lw=1, ls=(0, (4, 3)))
ax.text(mins(P("2026-12-14T22:57:00")), base + 16.5, f"baseline mean {base:.1f} % + 15-point budget", fontsize=8.5, color=T2)
ax.axhline(90, color=T2, lw=1, ls=(0, (1, 2)))
ax.text(mins(P("2026-12-14T22:57:00")), 91.5, "abort: 90 % for > 60 s", fontsize=8.5, color=T2)
ax.set_ylim(0, 100); ax.set_xlim(0, mins(P("2026-12-15T02:22:00")))
ticks = [mins(t0 + D.timedelta(minutes=m)) for m in range(10, 275, 30)]
ax.set_xticks(ticks)
ax.set_xticklabels([(t0 + D.timedelta(minutes=t)).strftime("%H:%M") for t in ticks])
ax.set_ylabel("RE busy, % (100 − idle)"); ax.set_xlabel("UTC, 14–15 Dec 2026 (5 s samples)")
ax.yaxis.grid(True, color=GRID, lw=0.8); ax.set_axisbelow(True)
ax.set_title("Routing-engine busy, SRX4100 (dev9), 370–480 generated flows", loc="left", fontsize=11, color=T1)
fig.tight_layout(); fig.savefig(f"{OUT}/fig5-srx4100-re-busy.png"); plt.close(fig)

# 6. Added mean RE busy over each node's own baseline mean, per test
def mean_in(series, a, b):
    return statistics.mean(v for t, v in series if a <= t <= b)
MO = json.load(open(f"{R}/re_busy_series.json"))            # vSRX morning, times HH:MM:SS
EV = json.load(open(f"{R}/re_busy_series_evening.json"))    # vSRX evening, ISO times
d1 = lambda a, b: mean_in(MO["direct1"], a, b) - mean_in(MO["direct1"], "03:05:00", "03:15:00")
ev = lambda n, a, b: mean_in(EV[n], a, b) - mean_in(EV[n], "2026-12-14T19:00:00", "2026-12-14T20:00:00")
sx = lambda a, b: mean_in(S, a, b) - base
tests = ["A\nSessions table", "B\nZone pairs", "C\nPair detail", "D\nTwo windows", "E\nDevice filter"]
series = [("vSRX direct1, dev9", BLUE, [d1("05:27:10", "05:37:15"), d1("05:38:24", "05:48:24"), d1("05:49:24", "05:59:30"),
                                        ev("direct1", "2026-12-14T20:21:42", "2026-12-14T20:31:45"), d1("06:00:03", "06:10:14")]),
          ("vSRX direct2, dev8", ORANGE, [ev("direct2", "2026-12-14T21:15:38", "2026-12-14T21:25:42"),
                                          ev("direct2", "2026-12-14T21:25:42", "2026-12-14T21:35:50"),
                                          ev("direct2", "2026-12-14T21:36:49", "2026-12-14T21:47:00"), None, None]),
          ("SRX4100, dev9", AQUA, [sx(a, b) for a, b in (W[1][1:], W[2][1:], W[3][1:], W[6][1:], W[4][1:])])]
series = [(lab, c, [None if v is None else round(v, 1) for v in vals]) for lab, c, vals in series]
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
ax.set_ylim(0, 60); ax.set_ylabel("Added RE busy, points of mean busy\nover the node's own baseline mean")
ax.yaxis.grid(True, color=GRID, lw=0.8); ax.set_axisbelow(True)
ax.legend(loc="upper left", bbox_to_anchor=(0, 1.02), ncol=4, frameon=False, fontsize=9)
ax.set_title("Added RE busy per test (means), all platforms and builds", loc="left", fontsize=11, color=T1, pad=22)
fig.tight_layout(); fig.savefig(f"{OUT}/fig6-added-busy.png"); plt.close(fig)
print("ok")
