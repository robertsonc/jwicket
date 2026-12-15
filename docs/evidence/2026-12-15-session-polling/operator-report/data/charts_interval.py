"""fig7 and fig8 for the SRX4100 interval test (section 13). Usage: charts_interval.py DATA_DIR [FIGURE_DIR].

Busy figures are means of 5 s samples, both window endpoints included, minus the no-browser baseline mean.
Per-process shares come from cumulative CPU seconds (srx4100_interval_processes.json), minus each process's
own baseline share. "Not attributed" is the rest of the added mean busy.
"""
import json, sys, statistics, datetime as D
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

R = sys.argv[1]
OUT = sys.argv[2] if len(sys.argv) > 2 else R
BLUE, ORANGE, AQUA, NEUTRAL, T1, T2, GRID = "#257de0", "#f47230", "#00b894", "#c4c4c4", "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": GRID, "axes.labelcolor": T2, "xtick.color": T2,
                     "ytick.color": T2, "text.color": T1, "axes.spines.top": False, "axes.spines.right": False})
P = lambda s: D.datetime.fromisoformat(s)

S = json.load(open(f"{R}/srx4100_interval_re_busy_series.json"))["srx4100"]
DAY = "2026-12-15T"
W = [("Baseline", "03:09:00", "03:19:00"), ("U5", "03:49:59", "04:00:00"), ("U10", "04:00:40", "04:10:40"),
     ("U30", "04:11:17", "04:26:17"), ("F10", "04:26:56", "04:36:56"), ("U5b", "04:37:35", "04:47:35"),
     ("POST", "04:48:05", "04:53:05")]
mean_in = lambda a, b: statistics.mean(v for t, v in S if DAY + a <= t <= DAY + b)
base = mean_in(W[0][1], W[0][2])

# 7. RE busy over the interval test
t0 = P(DAY + "03:05:00")
mins = lambda s: (P(s) - t0).total_seconds() / 60
fig, ax = plt.subplots(figsize=(11, 4.4), dpi=150)
for i, (n, a, b) in enumerate(W):
    ax.axvspan(mins(DAY + a), mins(DAY + b), color="#f1f1f1" if i % 2 else "#f7f7f7", lw=0)
    ax.text((mins(DAY + a) + mins(DAY + b)) / 2, 99, n, ha="center", va="top", fontsize=8.5, color=T2)
pts = [(mins(t), v) for t, v in S if DAY + "03:05:00" <= t <= DAY + "04:55:00"]
ax.plot([p[0] for p in pts], [p[1] for p in pts], color=AQUA, lw=0.9, solid_capstyle="round")
ax.axhline(base + 15, color=T2, lw=1, ls=(0, (4, 3)))
ax.text(mins(DAY + "03:20:00"), base + 16.5, f"baseline mean {base:.1f} % + 15-point budget", fontsize=8.5, color=T2)
ax.axhline(90, color=T2, lw=1, ls=(0, (1, 2)))
ax.text(mins(DAY + "03:20:00"), 91.5, "abort: 90 % for > 60 s", fontsize=8.5, color=T2)
ax.set_ylim(0, 100); ax.set_xlim(0, mins(DAY + "04:55:00"))
ticks = list(range(0, 111, 15))
ax.set_xticks(ticks); ax.set_xticklabels([(t0 + D.timedelta(minutes=m)).strftime("%H:%M") for m in ticks])
ax.set_ylabel("RE busy, % (100 − idle)"); ax.set_xlabel("UTC, 15 Dec 2026 (5 s samples)")
ax.yaxis.grid(True, color=GRID, lw=0.8); ax.set_axisbelow(True)
ax.set_title("Routing-engine busy, SRX4100 interval test (dev9), 370 generated flows", loc="left", fontsize=11, color=T1)
fig.tight_layout(); fig.savefig(f"{OUT}/fig7-srx4100-interval-re-busy.png"); plt.close(fig)

# 8. Added mean RE busy per window, split by process
PR = json.load(open(f"{R}/srx4100_interval_processes.json"))["windows"]
pb = PR["BASE"]["percent_of_re"]
labels = {"U5": "U5\n5 s, ~400 rows", "U10": "U10\n10 s, ~400 rows", "U30": "U30\n30 s, ~400 rows",
          "F10": "F10\n10 s, 100 rows", "U5b": "U5b\n5 s again"}
parts = [("J-Wicket (cscript)", BLUE, "cscript"), ("sshd (NETCONF transport)", AQUA, "sshd"),
         ("mgd (runs the RPC)", ORANGE, "mgd"), ("Not attributed", NEUTRAL, None)]
fig, ax = plt.subplots(figsize=(10, 4.6), dpi=150)
for i, (k, a, b) in enumerate([w for w in W if w[0] in labels]):
    added = mean_in(a, b) - base
    vals = [max(0.0, PR[k]["percent_of_re"][p] - pb[p]) for _, _, p in parts[:3]]
    vals.append(max(0.0, added - sum(vals)))
    y = 0.0
    for j, ((name, color, _), v) in enumerate(zip(parts, vals)):
        ax.bar(i, v, bottom=y, width=0.56, color=color, edgecolor="white", linewidth=2, zorder=3,
               hatch="///" if color == NEUTRAL else None, label=name if i == 0 else None)
        if v >= 2.2:
            ax.text(i, y + v / 2, f"{v:.1f}", ha="center", va="center", fontsize=8,
                    color="white" if color in (BLUE,) else T1, zorder=4)
        y += v
    ax.text(i, y + 0.8, f"+{added:.1f}", ha="center", va="bottom", fontsize=9, color=T1, zorder=4)
ax.axhline(15, color=T2, lw=1, ls=(0, (4, 3)), zorder=2, label="B1 budget, +15 points")
ax.set_xticks(range(len(labels))); ax.set_xticklabels(list(labels.values()), fontsize=9)
ax.set_ylim(0, 40); ax.set_ylabel("Added RE busy, points of mean busy\nover the no-browser baseline mean")
ax.yaxis.grid(True, color=GRID, lw=0.8); ax.set_axisbelow(True)
ax.legend(loc="upper left", bbox_to_anchor=(0, 1.02), ncol=5, frameon=False, fontsize=8.5)
ax.set_title("Where the added RE busy goes, SRX4100 interval test", loc="left", fontsize=11, color=T1, pad=22)
fig.tight_layout(); fig.savefig(f"{OUT}/fig8-srx4100-interval-by-process.png"); plt.close(fig)
print("ok")
