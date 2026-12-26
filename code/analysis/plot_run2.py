#!/usr/bin/env python3
"""
plot_run2.py - figures + summary table for run 2, from trials.csv (parse_run2.py).

Owner: Mohammad (Group 10). Every point / bar = mean over the 5 repeats of that setup,
error bar = standard deviation. RTT = per-trial median ping RTT while the bulk runs.

Usage (repo root):
  python3 code/analysis/plot_run2.py results/run2/trials.csv -o results/run2
"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

COL = {"fifo": "#f47230", "codel": "#00b894", "fq_codel": "#257de0"}   # fixed per queue type
NAME = {"fifo": "FIFO", "codel": "CoDel", "fq_codel": "FQ-CoDel"}
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
PKT_MS = 1500 * 8 / 10e6 * 1000          # one 1500-byte packet at 10 Mbps = 1.2 ms

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10.5, "axes.edgecolor": INK2,
    "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "legend.frameon": False, "savefig.dpi": 160, "savefig.bbox": "tight",
})


def agg(df, by, col):
    g = df.groupby(by)[col].agg(["mean", "std", "count"]).reset_index()
    g["std"] = g["std"].fillna(0)
    return g


def save(fig, out, name, note=None):
    if note:
        fig.text(0.01, -0.02, note, fontsize=8.5, color=INK2, ha="left", va="top")
    fig.savefig(out / name)
    plt.close(fig)


def lines_vs(ax, df, x, col, qd=("fifo", "codel", "fq_codel"), label_end=True):
    for q in qd:
        g = agg(df[df.qdisc == q], x, col).sort_values(x)
        if g.empty:
            continue
        ax.errorbar(g[x], g["mean"], yerr=g["std"], color=COL[q], lw=2, marker="o", ms=6,
                    capsize=3, elinewidth=1, label=NAME[q])
        if label_end:
            ax.annotate(NAME[q], (g[x].iloc[-1], g["mean"].iloc[-1]), xytext=(8, 0),
                        textcoords="offset points", color=INK, va="center", fontsize=10)


def bars(ax, df, cat, cats, col, qd=("fifo", "codel", "fq_codel"), fmt="{:.0f}", catname=None):
    w = 0.8 / len(qd)
    for i, q in enumerate(qd):
        g = agg(df[df.qdisc == q], cat, col).set_index(cat).reindex(cats)
        xs = [j + (i - (len(qd) - 1) / 2) * w for j in range(len(cats))]
        ax.bar(xs, g["mean"], w * 0.92, yerr=g["std"], color=COL[q], capsize=2,
               error_kw=dict(elinewidth=1, ecolor=INK2), label=NAME[q])
        for xx, v, e in zip(xs, g["mean"], g["std"]):
            if pd.notna(v):
                ax.annotate(fmt.format(v), (xx, v + (e if pd.notna(e) else 0)), xytext=(0, 3), textcoords="offset points",
                            ha="center", va="bottom", fontsize=8.5, color=INK)
    ax.set_xticks(range(len(cats)))
    ax.set_xticklabels([catname.get(c, c) for c in cats] if catname else cats)
    ax.grid(axis="x", visible=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("trials", nargs="?", default="results/run2/trials.csv")
    ap.add_argument("-o", "--out", default="results/run2")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    d = pd.read_csv(a.trials)

    small = d[d.probe_sizes == "10-100"]
    std10 = small[small.rate_mbit == 10]
    base = std10[std10.direction == "none"]
    e1 = std10[(std10.direction == "down") & (std10.bulk == "cont") & (std10.dest == "hDst")]
    base_rtt = base.rtt_median_ms.mean()
    base_fct = base.fct100_median_ms.mean()

    # ---- E1: RTT vs limit ---------------------------------------------------------
    fig, ax = plt.subplots(figsize=(8.2, 4.6))
    lim = sorted(e1.limit.unique())
    ax.plot(lim, [l * PKT_MS for l in lim], ls=":", color=INK2, lw=1.5)
    ax.annotate("prediction for a full FIFO buffer:\nlimit × 1.2 ms", (100, 100 * PKT_MS), xytext=(-10, 14),
                textcoords="offset points", ha="right", fontsize=9, color=INK2)
    ax.axhline(base_rtt, ls="--", color=INK2, lw=1)
    ax.annotate(f"no download: {base_rtt:.2f} ms", (lim[0], base_rtt), xytext=(0, 5),
                textcoords="offset points", fontsize=9, color=INK2)
    lines_vs(ax, e1, "limit", "rtt_median_ms")
    ax.set_yscale("log"); ax.set_xscale("log")
    ax.set_xticks(lim); ax.set_xticklabels(lim); ax.minorticks_off()
    ax.set_yticks([0.1, 1, 10, 100, 1000]); ax.set_yticklabels(["0.1", "1", "10", "100", "1000"])
    ax.set_xlabel("queue limit (packets)"); ax.set_ylabel("ping RTT during download, median (ms)")
    ax.set_title("E1  FIFO delay grows with the buffer; FQ-CoDel stays near 1 ms")
    ax.set_xlim(lim[0] * 0.85, lim[-1] * 1.6)
    save(fig, out, "e1_rtt_vs_limit.png", "10 Mbps bottleneck, continuous download hBulk → hDst. "
         "Mean of 5 repeats ± std; log scales.")

    # ---- E1: FCT vs limit (10 KB and 100 KB) ----------------------------------------
    fig, axs = plt.subplots(1, 2, figsize=(10, 4.2), sharey=True)
    for ax, size in zip(axs, (10, 100)):
        b = base[f"fct{size}_median_ms"].mean()
        ax.axhline(b, ls="--", color=INK2, lw=1)
        ax.annotate(f"no download: {b:.0f} ms", (lim[0], b), xytext=(0, 5),
                    textcoords="offset points", fontsize=9, color=INK2)
        lines_vs(ax, e1, "limit", f"fct{size}_median_ms", label_end=False)
        ax.set_xscale("log"); ax.set_yscale("log"); ax.minorticks_off()
        ax.set_xticks(lim); ax.set_xticklabels(lim)
        ax.set_yticks([10, 100, 1000]); ax.set_yticklabels(["10", "100", "1000"])
        ax.set_xlabel("queue limit (packets)"); ax.set_title(f"{size} KB page")
        ax.set_xlim(lim[0] * 0.85, lim[-1] * 1.7)
    axs[0].set_ylabel("flow completion time, median (ms)")
    axs[0].legend(loc="upper left", bbox_to_anchor=(0, 0.93))
    fig.suptitle("E1  A 100 KB page takes 2.2 s behind a full FIFO, 0.19 s with FQ-CoDel",
                 x=0.01, ha="left", fontweight="bold", fontsize=12)
    fig.subplots_adjust(top=0.84)
    save(fig, out, "e1_fct_vs_limit.png", "FIFO at limit 20 is slow for 10 KB pages because "
         "the tiny buffer drops connection set-up packets (1 s retry).")

    # ---- E1: goodput and drops ---------------------------------------------------------
    fig, axs = plt.subplots(1, 2, figsize=(10, 4))
    lines_vs(axs[0], e1, "limit", "goodput_mbps", label_end=False)
    axs[0].set_ylim(0, 10); axs[0].set_ylabel("download goodput (Mbps)"); axs[0].set_title("Goodput")
    lines_vs(axs[1], e1, "limit", "drops_down", label_end=False)
    axs[1].set_ylabel("packets dropped at r1 (per trial)"); axs[1].set_title("Drops")
    for ax in axs:
        ax.set_xscale("log"); ax.minorticks_off(); ax.set_xticks(lim); ax.set_xticklabels(lim)
        ax.set_xlabel("queue limit (packets)")
    axs[0].legend(loc="lower right")
    fig.suptitle("E1  Same download speed for all three; CoDel and FQ-CoDel drop more on purpose",
                 x=0.01, ha="left", fontweight="bold", fontsize=12)
    fig.subplots_adjust(top=0.84)
    save(fig, out, "e1_goodput_drops.png", "Goodput = iperf3 application data; the link also "
         "carries ping, the probe flows and TCP/IP headers.")

    # ---- E2: direction -----------------------------------------------------------------
    e2 = std10[(std10.bulk == "cont") & (std10.dest == "hDst") & (std10.limit == 500)
               & std10.direction.isin(["down", "up", "both"])]
    fig, ax = plt.subplots(figsize=(7.2, 4.2))
    bars(ax, e2, "direction", ["down", "up", "both"], "rtt_median_ms",
         catname={"down": "download", "up": "upload", "both": "both at once"})
    ax.set_ylabel("ping RTT during transfer, median (ms)"); ax.legend(loc="upper right")
    ax.set_title("E2  Uploads cause bufferbloat too; FQ-CoDel fixes every direction")
    save(fig, out, "e2_direction.png", "Limit 500. The ping's request crosses r1's queue and "
         "its reply crosses r2's queue, so either full queue delays it.")

    # ---- E3: bulk size ------------------------------------------------------------------
    e3 = std10[(std10.direction == "down") & (std10.dest == "hDst") & (std10.limit == 100)]
    cats = ["1M", "10M", "100M", "cont"]
    names = {"1M": "1 MB", "10M": "10 MB", "100M": "100 MB", "cont": "endless (30 s)"}
    fig, axs = plt.subplots(1, 2, figsize=(10.5, 4.2))
    bars(axs[0], e3, "bulk", cats, "drops_down", catname=names)
    axs[0].set_ylabel("packets dropped at r1 (per trial)"); axs[0].set_title("Drops")
    bars(axs[1], e3, "bulk", cats, "rtt_median_ms", catname=names, fmt="{:.0f}")
    axs[1].set_ylabel("ping RTT during download, median (ms)"); axs[1].set_title("Delay")
    axs[0].legend(loc="upper left")
    fig.suptitle("E3  Longer downloads drop more; even a 1 MB download delays FIFO traffic",
                 x=0.01, ha="left", fontweight="bold", fontsize=12)
    fig.subplots_adjust(top=0.84)
    save(fig, out, "e3_bulk_size.png", "Limit 100. The 100 MB download runs about 100 s, "
         "the endless one 30 s, so it drops more in total.")

    # ---- E4: destination -------------------------------------------------------------
    e4 = std10[(std10.direction == "down") & (std10.bulk == "cont") & (std10.limit == 500)]
    fig, ax = plt.subplots(figsize=(7.2, 4.2))
    bars(ax, e4, "dest", ["hDst", "hSink", "hLocal"], "rtt_median_ms",
         catname={"hDst": "hDst\n(same computer)", "hSink": "hSink\n(other home computer)",
                  "hLocal": "hLocal\n(does not cross the link)"})
    ax.set_ylabel("ping RTT to hDst, median (ms)"); ax.legend(loc="upper right")
    ax.set_title("E4  The shared link causes the delay, not the shared computer")
    save(fig, out, "e4_destination.png", "Limit 500. hLocal's transfer is capped at 10 Mbps on its own "
         "link (r1-eth3), so it is just as heavy but never enters the bottleneck queue.")

    # ---- E5: big flows -----------------------------------------------------------------
    e5 = d[d.probe_sizes.isin(["1000", "10000"])].copy()
    e5["setup"] = e5.limit.astype(str)
    fig, axs = plt.subplots(1, 2, figsize=(10, 4.2))
    for ax, size in zip(axs, (1000, 10000)):
        sub = e5[e5.probe_sizes == str(size)].copy()
        sub[f"fct_s"] = sub[f"fct{size}_median_ms"] / 1000
        bars(ax, sub, "limit", [100, 500], "fct_s", qd=("fifo", "fq_codel"), fmt="{:.1f}",
             catname={100: "limit 100", 500: "limit 500"})
        ax.set_title(f"{size // 1000} MB transfer next to the download")
        ax.set_ylabel("completion time, median (s)")
    axs[0].legend(loc="upper left")
    fig.suptitle("E5  FQ-CoDel gives big transfers a fair, predictable share",
                 x=0.01, ha="left", fontweight="bold", fontsize=12)
    fig.subplots_adjust(top=0.84)
    save(fig, out, "e5_big_flows.png", "One size per trial, 60 s. A fair half of 10 Mbps "
         "would finish 1 MB in about 1.6 s and 10 MB in about 16 s.")

    # ---- E6: link speed ---------------------------------------------------------------
    e6 = small[(small.direction == "down") & (small.bulk == "cont") & (small.dest == "hDst")
               & (small.limit == 500) & small.qdisc.isin(["fifo", "fq_codel"])]
    fig, ax = plt.subplots(figsize=(7.2, 4.4))
    rates = [5, 10, 20]
    ax.plot(rates, [500 * 1500 * 8 / (r * 1e6) * 1000 for r in rates], ls=":", color=INK2, lw=1.5)
    ax.annotate("prediction for a full FIFO buffer:\n500 packets × 1500 bytes ÷ speed", (10, 600),
                xytext=(0, -16), textcoords="offset points", ha="center", va="top", fontsize=9, color=INK2)
    lines_vs(ax, e6, "rate_mbit", "rtt_median_ms", qd=("fifo", "fq_codel"))
    ax.set_xscale("log"); ax.set_yscale("log"); ax.minorticks_off()
    ax.set_xticks(rates); ax.set_xticklabels([f"{r} Mbps" for r in rates])
    ax.set_yticks([0.1, 1, 10, 100, 1000]); ax.set_yticklabels(["0.1", "1", "10", "100", "1000"])
    ax.set_xlim(4.3, 30)
    ax.set_xlabel("bottleneck speed set in tc"); ax.set_ylabel("ping RTT during download, median (ms)")
    ax.set_title("E6  Halving the speed doubles FIFO's delay; FQ-CoDel stays near 1 ms")
    save(fig, out, "e6_link_speed.png", "Limit 500. FIFO's delay matches the set speed, so the queue drained at that rate, "
         "although iperf3 goodput was lower (about 2–4 / 7.5 / 13 Mbps).")

    # ---- summary table ---------------------------------------------------------------------
    keys = ["qdisc", "limit", "direction", "bulk", "dest", "probe_sizes", "rate_mbit"]
    metrics = ["rtt_median_ms", "rtt_p95_ms", "ping_loss_pct", "fct10_median_ms", "fct100_median_ms",
               "fct1000_median_ms", "fct10000_median_ms", "goodput_mbps", "drops_down", "drops_up",
               "backlog_down_median_pkts", "backlog_up_median_pkts", "freeze_s"]
    g = d.groupby(keys)[metrics].agg(["mean", "std"])
    g.columns = [f"{m}_{s}" for m, s in g.columns]
    g["n_trials"] = d.groupby(keys).size()
    g.round(2).reset_index().to_csv(out / "summary.csv", index=False)
    print("figures + summary.csv ->", out)


if __name__ == "__main__":
    main()
