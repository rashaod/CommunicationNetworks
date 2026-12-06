#!/usr/bin/env python3
"""
plot_results.py - summary table + plots from trials.csv (output of parse_trials.py).

Owner: Layan Awawde (Group 10)

For every condition (qdisc x queue limit) it reports mean and standard
deviation across the repeated trials, and draws one line per queue type:
  rtt_vs_limit.png      median and p95 RTT vs queue limit (+ unloaded baseline)
  fct_vs_limit.png      median and p95 short-flow FCT vs queue limit (+ baseline)
  goodput_vs_limit.png  bulk TCP goodput vs queue limit
  summary.csv           the numbers behind the plots

Usage (repo root):
  python3 code/analysis/plot_results.py results/trials.csv -o results/plots
"""

import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker  # noqa: F401
import pandas as pd

STYLE = {"fifo": dict(label="FIFO / DropTail (pfifo)", color="#d1495b", marker="o"),
         "codel": dict(label="CoDel", color="#edae49", marker="^"),
         "pie": dict(label="PIE", color="#66a182", marker="D"),
         "fq_codel": dict(label="FQ-CoDel", color="#00798c", marker="s")}

METRICS = ["rtt_median_ms", "rtt_p95_ms", "rtt_inflation_ms", "ping_loss_pct",
           "fct_median_ms", "fct_p95_ms", "fct_failed",
           "goodput_mbps", "goodput_steady_mbps", "tcp_retransmits",
           "qdisc_dropped", "qdisc_drop_pct", "rtt_idle_median_ms",
           "q_backlog_mean_pkts", "q_backlog_max_pkts", "q_sojourn_est_ms", "q_drops"]


def summarize(df):
    loaded = df[df["qdisc"] != "baseline"].copy()
    cols = [c for c in METRICS if c in loaded.columns]
    g = loaded.groupby(["qdisc", "limit"])[cols]
    s = g.agg(["mean", "std", "count"])
    s.columns = [f"{m}_{stat}" for m, stat in s.columns]
    return s.reset_index()


def baseline_value(df, col, fallback=None):
    """Median of the baseline (no-download) trials; if there are none, the
    median of `fallback` (e.g. rtt_idle_median_ms: run_trial.py pings 5 s
    before the download starts in every trial)."""
    b = df.loc[df["qdisc"] == "baseline", col].dropna() if col in df else pd.Series(dtype=float)
    if not len(b) and fallback and fallback in df:
        b = df[fallback].dropna()
    return float(b.median()) if len(b) else None


def line_plot(ax, summ, metric, ylabel, title, base=None):
    for q, st in STYLE.items():
        d = summ[summ["qdisc"] == q].sort_values("limit")
        if d.empty or f"{metric}_mean" not in d:
            continue
        ax.errorbar(d["limit"], d[f"{metric}_mean"], yerr=d[f"{metric}_std"].fillna(0),
                    capsize=4, linewidth=2, markersize=6, **st)
    if base is not None:
        ax.axhline(base, color="gray", linestyle="--", linewidth=1.2, label="unloaded baseline")
    ax.set_xscale("log")
    limits = sorted(summ["limit"].dropna().unique())
    ax.set_xticks(limits)
    ax.xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
    ax.set_xticklabels([str(int(x)) for x in limits])
    ax.set_xlabel("Queue limit (packets)")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=9)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("trials_csv", type=Path)
    ap.add_argument("-o", "--outdir", type=Path, default=Path("plots"))
    a = ap.parse_args(argv)

    df = pd.read_csv(a.trials_csv)
    a.outdir.mkdir(parents=True, exist_ok=True)
    summ = summarize(df)
    summ.to_csv(a.outdir / "summary.csv", index=False, float_format="%.3f")
    n = int(summ.filter(like="_count").max().max()) if len(summ) else 0
    note = f"mean ± std over {n} runs per condition" if n > 1 else "single run per condition (preliminary)"

    # RTT
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    line_plot(axes[0], summ, "rtt_median_ms", "RTT (ms)", "Median RTT of the probe flow",
              baseline_value(df, "rtt_median_ms", "rtt_idle_median_ms"))
    line_plot(axes[1], summ, "rtt_p95_ms", "RTT (ms)", "95th-percentile RTT",
              baseline_value(df, "rtt_p95_ms"))
    fig.suptitle(f"Ping RTT under a concurrent bulk download, 10 Mbps bottleneck ({note})", fontsize=10)
    fig.tight_layout()
    fig.savefig(a.outdir / "rtt_vs_limit.png", dpi=150)
    plt.close(fig)

    # FCT
    if "fct_median_ms_mean" in summ and summ["fct_median_ms_mean"].notna().any():
        fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
        line_plot(axes[0], summ, "fct_median_ms", "FCT (ms)", "Median FCT, 100 KB short flows",
                  baseline_value(df, "fct_median_ms"))
        line_plot(axes[1], summ, "fct_p95_ms", "FCT (ms)", "95th-percentile FCT",
                  baseline_value(df, "fct_p95_ms"))
        fig.suptitle(f"Short-flow completion time ({note})", fontsize=10)
        fig.tight_layout()
        fig.savefig(a.outdir / "fct_vs_limit.png", dpi=150)
        plt.close(fig)

    # Goodput
    fig, ax = plt.subplots(figsize=(5.8, 4.2))
    line_plot(ax, summ, "goodput_mbps", "Goodput (Mbps)", f"Bulk TCP goodput ({note})")
    ax.axhline(10, color="black", linestyle=":", linewidth=1, label="link rate 10 Mbps")
    ax.set_ylim(0, 11)
    ax.legend(fontsize=9)
    fig.tight_layout()
    fig.savefig(a.outdir / "goodput_vs_limit.png", dpi=150)
    plt.close(fig)

    print(f"wrote summary.csv and plots to {a.outdir}")


if __name__ == "__main__":
    main()
