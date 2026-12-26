#!/usr/bin/env python3
"""
plot_run2_extra.py - the figures added after the TA's feedback (Mohammad, Group 10).

Data presentation (what happened during the runs)
  d1_timeline.png      one FIFO and one FQ-CoDel trial over time: ping RTT and r1's queue
  d2_cdf_rtt.png       CDF of every ping sample during the download, limit 500
  d3_cdf_fct.png       CDF of every 100 KB page load, limit 500
Relationships and insights
  r1_predicted_vs_measured.png   FIFO delay vs the full-buffer prediction, all limits and speeds
  r2_delay_tradeoffs.png         per trial: drops and goodput against delay
  r3_fct_vs_rtt.png              per trial: page load time against RTT (how many round trips a page costs)

Usage (repo root, after parse_run2.py):
  python3 code/analysis/plot_run2_extra.py data/run2 results/run2/trials.csv -o results/run2
"""
import argparse, csv, re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

COL = {"fifo": "#f47230", "codel": "#00b894", "fq_codel": "#257de0", "none": "#8a8a8a"}
NAME = {"fifo": "FIFO", "codel": "CoDel", "fq_codel": "FQ-CoDel", "none": "no download"}
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
PING = re.compile(r"^\[(\d+\.\d+)\].*time=([\d.]+) ms")
plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10.5, "axes.edgecolor": INK2,
    "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "legend.frameon": False, "savefig.dpi": 160, "savefig.bbox": "tight",
})


def pings(trial_dir):
    out = []
    for line in open(Path(trial_dir) / "ping.txt"):
        m = PING.match(line)
        if m:
            out.append((float(m.group(1)), float(m.group(2))))
    return out


def ping_window(trial_dir, dur=30.0, skip=2.0):
    """RTT samples while the bulk runs (bulk starts 5 s after the first ping)."""
    p = pings(trial_dir)
    if not p:
        return []
    t0 = p[0][0] + 5.0
    return [r for t, r in p if t0 + skip <= t <= t0 + dur]


def save(fig, out, name, note=None):
    if note:
        fig.text(0.01, -0.02, note, fontsize=8.5, color=INK2, ha="left", va="top", wrap=True)
    fig.savefig(out / name)
    plt.close(fig)


def ecdf(ax, xs, **kw):
    xs = np.sort(np.asarray(xs))
    ax.step(xs, np.arange(1, len(xs) + 1) / len(xs), where="post", lw=2, **kw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("datadir", nargs="?", default="data/run2")
    ap.add_argument("trials", nargs="?", default="results/run2/trials.csv")
    ap.add_argument("-o", "--out", default="results/run2")
    a = ap.parse_args()
    data, out = Path(a.datadir), Path(a.out)
    d = pd.read_csv(a.trials)
    ok = d[(d.freeze_in_bulk_s.fillna(0) < 1)]          # trials without a VM freeze in the transfer
    small = ok[ok.probe_sizes == "10-100"]
    e1 = small[(small.direction == "down") & (small.bulk == "cont") & (small.dest == "hDst")
               & (small.rate_mbit == 10)]

    def pick(qd, limit=500):
        """The clean repeat closest to its setup's median RTT (a typical trial, not the best)."""
        s = e1[(e1.qdisc == qd) & (e1.limit == limit)]
        med = s.rtt_median_ms.median()
        return data / s.iloc[(s.rtt_median_ms - med).abs().argsort().iloc[0]].trial

    # ---- D1: one trial over time ----------------------------------------------------------
    fig, axs = plt.subplots(2, 2, figsize=(11, 6), sharex=True, gridspec_kw={"hspace": 0.15})
    for col, qd in enumerate(("fifo", "fq_codel")):
        t = pick(qd)
        p = pings(t)
        t0 = p[0][0] + 5.0
        ax = axs[0, col]
        ax.plot([x - t0 for x, _ in p], [r for _, r in p], color=COL[qd], lw=1.2)
        ax.set_title(f"{NAME[qd]}, limit 500", color=INK)
        ax.set_ylim(0, 800)
        q = list(csv.DictReader(open(t / "queue_down.csv")))
        ax = axs[1, col]
        ax.fill_between([float(r["time_s"]) - 8 for r in q], [int(r["backlog_pkts"]) for r in q],
                        color=COL[qd], alpha=0.35, lw=0)
        ax.plot([float(r["time_s"]) - 8 for r in q], [int(r["backlog_pkts"]) for r in q], color=COL[qd], lw=1)
        ax.set_ylim(0, 520); ax.set_xlim(-5, 34)
        ax.set_xlabel("seconds since the download started")
        for ax in axs[:, col]:
            ax.axvspan(0, 30, color="#000000", alpha=0.035, lw=0)
            ax.axvline(0, color=INK2, lw=1, ls="--")
    axs[0, 0].set_ylabel("ping RTT (ms)"); axs[1, 0].set_ylabel("packets waiting in r1's queue")
    axs[0, 0].annotate("download starts", (0, 760), xytext=(4, 0), textcoords="offset points",
                       fontsize=9, color=INK2, va="center")
    fig.suptitle("D1  FIFO's queue fills within ~10 s and ping climbs to 500–700 ms; FQ-CoDel's queue stays nearly empty",
                 x=0.01, ha="left", fontweight="bold", fontsize=12)
    fig.subplots_adjust(top=0.88)
    save(fig, out, "d1_timeline.png", "How to read: top = every ping over one typical trial, "
         "bottom = how many packets were waiting in the download queue at that moment (sampled every 0.1 s). "
         "The shaded band is the 30 s download. With FQ-CoDel the queue stays near the bottom.")

    # ---- D2: CDF of all ping samples, limit 500 ----------------------------------------------
    fig, ax = plt.subplots(figsize=(8, 4.4))
    base = small[small.direction == "none"]
    allb = [r for tr in base.trial for _, r in pings(data / tr)]
    ecdf(ax, allb, color=COL["none"], label=NAME["none"])
    for qd in ("fq_codel", "codel", "fifo"):
        s = e1[(e1.qdisc == qd) & (e1.limit == 500)]
        xs = [r for tr in s.trial for r in ping_window(data / tr)]
        ecdf(ax, xs, color=COL[qd], label=NAME[qd])
    ax.set_xscale("log"); ax.set_xlim(0.03, 2000)
    ax.set_xticks([0.1, 1, 10, 100, 1000]); ax.set_xticklabels(["0.1", "1", "10", "100", "1000"])
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1]); ax.set_yticklabels(["0%", "25%", "50%", "75%", "100%"])
    ax.set_xlabel("ping RTT (ms, log scale)"); ax.set_ylabel("share of pings at or below this RTT")
    ax.legend(loc="center right")
    ax.set_title("D2  Half of FIFO's pings take over 0.5 s; FQ-CoDel's median is 1.2 ms, 95% under 11 ms")
    save(fig, out, "d2_cdf_rtt.png", "How to read: pick an RTT on the x-axis; the curve's height is the "
         "share of pings that were at least that fast. Further left = better. All pings during the download "
         "in all clean repeats at limit 500 (no download: the whole trial).")

    # ---- D3: CDF of 100 KB page loads, limit 500 --------------------------------------------
    fig, ax = plt.subplots(figsize=(8, 4.4))

    def fcts(trials):
        xs = []
        for tr in trials:
            for r in csv.DictReader(open(data / tr / "fct.csv")):
                if r["size_kb"] == "100" and r["fct_ms"] and not r["error"]:
                    xs.append(float(r["fct_ms"]))
        return xs

    ecdf(ax, fcts(base.trial), color=COL["none"], label=NAME["none"])
    for qd in ("fq_codel", "codel", "fifo"):
        ecdf(ax, fcts(e1[(e1.qdisc == qd) & (e1.limit == 500)].trial), color=COL[qd], label=NAME[qd])
    ax.set_xscale("log"); ax.set_xlim(50, 10000)
    ax.set_xticks([100, 300, 1000, 3000, 10000]); ax.set_xticklabels(["0.1", "0.3", "1", "3", "10"])
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1]); ax.set_yticklabels(["0%", "25%", "50%", "75%", "100%"])
    ax.set_xlabel("time to load a 100 KB page (s, log scale)"); ax.set_ylabel("share of page loads")
    ax.legend(loc="lower right")
    ax.set_title("D3  Behind FIFO 3 in 4 page loads take over 1 s; with FQ-CoDel none do")
    save(fig, out, "d3_cdf_fct.png", "How to read: as in D2. Every 100 KB download in all clean repeats "
         "at limit 500. FIFO median 2.4 s, FQ-CoDel median 0.19 s; FIFO also finishes fewer loads (42 vs 75), "
         "because each one takes longer.")

    # ---- R1: predicted vs measured FIFO delay -------------------------------------------------
    allsmall = d[d.probe_sizes == "10-100"]   # RTT is already cleaned of frozen pings, so keep every trial
    f = allsmall[(allsmall.qdisc == "fifo") & (small.direction == "down") & (small.bulk == "cont")
              & (small.dest == "hDst")].copy()
    f["pred"] = f.limit * 1500 * 8 / (f.rate_mbit * 1e6) * 1000
    fig, ax = plt.subplots(figsize=(6.6, 5.4))
    lo, hi = 15, 2000
    ax.plot([lo, hi], [lo, hi], color=INK2, ls=":", lw=1.5)
    ax.annotate("measured = predicted", (1100, 1100), xytext=(-6, 6), textcoords="offset points",
                ha="right", fontsize=9, color=INK2, rotation=38)
    for (r, sub), mk in zip(f.groupby("rate_mbit"), ("s", "o", "^")):
        ax.scatter(sub.pred, sub.rtt_median_ms, s=46, marker=mk, color=COL["fifo"], alpha=0.75,
                   edgecolor="white", lw=0.8, label=f"{r:g} Mbps")
    ax.set_xscale("log"); ax.set_yscale("log"); ax.set_xlim(lo, hi); ax.set_ylim(lo, hi)
    tk = [20, 50, 100, 200, 500, 1000]
    ax.set_xticks(tk); ax.set_xticklabels(tk); ax.set_yticks(tk); ax.set_yticklabels(tk); ax.minorticks_off()
    ax.set_xlabel("predicted delay of a full buffer (ms)\nlimit × 1500 bytes × 8 ÷ link speed")
    ax.set_ylabel("measured ping RTT, median (ms)")
    ax.legend(title="link speed", loc="upper left")
    ax.set_title("R1  One formula predicts FIFO's delay\nat every buffer size and speed")
    save(fig, out, "r1_predicted_vs_measured.png", "Each point = one trial (FIFO, continuous download). "
         "Points sit just under the line: the buffer is full about 90% of the time.")

    # ---- R2: what the low delay costs ---------------------------------------------------------
    fig, axs = plt.subplots(1, 2, figsize=(11, 4.4), sharex=True)
    for qd in ("fifo", "codel", "fq_codel"):
        s = e1[e1.qdisc == qd]
        axs[0].scatter(s.rtt_median_ms, s.drops_down, s=34, color=COL[qd], alpha=0.75, edgecolor="white",
                       lw=0.6, label=NAME[qd])
        axs[1].scatter(s.rtt_median_ms, s.goodput_mbps, s=34, color=COL[qd], alpha=0.75, edgecolor="white", lw=0.6)
    for ax in axs:
        ax.set_xscale("log"); ax.set_xlim(0.5, 1000); ax.minorticks_off()
        ax.set_xticks([1, 10, 100, 1000]); ax.set_xticklabels(["1", "10", "100", "1000"])
        ax.set_xlabel("ping RTT during download, median (ms)")
    axs[0].set_ylabel("packets dropped at r1"); axs[0].set_title("Lower delay costs drops")
    axs[1].set_ylabel("download goodput (Mbps)"); axs[1].set_ylim(0, 10)
    axs[1].set_title("but not download speed")
    axs[0].legend(loc="upper right")
    fig.suptitle("R2  CoDel and FQ-CoDel buy 50–500× lower delay with more drops, at the same download speed",
                 x=0.01, ha="left", fontweight="bold", fontsize=12)
    fig.subplots_adjust(top=0.82)
    save(fig, out, "r2_delay_tradeoffs.png", "Each point = one trial of E1 (all limits). FIFO's points "
         "spread right as the buffer grows; the other two stay at the left with a similar goodput.")

    # ---- R3: page load time vs RTT -------------------------------------------------------------
    fig, ax = plt.subplots(figsize=(7.4, 4.8))
    allp = small[(small.direction == "down") & (small.rate_mbit == 10)].dropna(subset=["rtt_median_ms", "fct100_median_ms"])
    for qd in ("fifo", "codel", "fq_codel"):
        s = allp[allp.qdisc == qd]
        ax.scatter(s.rtt_median_ms, s.fct100_median_ms, s=30, color=COL[qd], alpha=0.7, edgecolor="white",
                   lw=0.6, label=NAME[qd])
    fit = allp[allp.qdisc == "fifo"]
    k, c = np.polyfit(fit.rtt_median_ms, fit.fct100_median_ms, 1)
    xs = np.array([20, 700])
    ax.plot(xs, k * xs + c, color=INK2, ls="--", lw=1.2)
    ax.text(0.30, 0.93, f"dashed line = FIFO fit:\nload time ≈ {k:.1f} × RTT + {c:.0f} ms", transform=ax.transAxes,
            fontsize=9.5, color=INK2, va="top")
    ax.set_xlabel("ping RTT during download, median (ms)"); ax.set_ylabel("100 KB page load, median (ms)")
    ax.legend(loc="upper left")
    ax.set_title(f"R3  A 100 KB page costs about {k:.0f} round trips, so FIFO's delay multiplies")
    save(fig, out, "r3_fct_vs_rtt.png", "Each point = one trial with a download (E1–E4, 10 Mbps). "
         "TCP needs several round trips to set up and ramp up, so every extra ms of queue delay is paid several times.")
    print("extra figures ->", out, f"(R3 slope {k:.2f}, intercept {c:.0f} ms)")


if __name__ == "__main__":
    main()
