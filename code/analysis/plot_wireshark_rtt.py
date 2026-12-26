#!/usr/bin/env python3
"""
plot_wireshark_rtt.py - TCP RTT of the download flow, as Wireshark computes it (tcp.analysis.ack_rtt),
FIFO vs FQ-CoDel at limit 500, from the tcpdump captures on router r1 (Mohammad, Group 10).

Input CSVs were exported on the VM with (outgoing copies only, then the download's TCP stream):
  tshark -r captures/fifo500_r1.pcap -Y 'sll.pkttype == 4' -w fifo_out.pcap
  tshark -r fifo_out.pcap -Y "tcp.stream==2 && tcp.analysis.ack_rtt" -T fields \
         -e frame.time_relative -e tcp.analysis.ack_rtt -E separator=, > fifo_rtt.csv
Gaps of more than 1 s between packets are VM freezes (the whole VM paused) and are shaded.

Usage (repo root): python3 code/analysis/plot_wireshark_rtt.py
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10.5, "axes.edgecolor": INK2,
                     "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.grid": True, "grid.color": GRID,
                     "axes.axisbelow": True, "axes.titlesize": 12, "axes.titleweight": "bold",
                     "axes.titlelocation": "left", "savefig.dpi": 160, "savefig.bbox": "tight"})


def load(path):
    a = np.genfromtxt(path, delimiter=",", invalid_raise=False)
    a = a[~np.isnan(a).any(axis=1)]
    t = a[:, 0] - a[0, 0]
    return t, a[:, 1] * 1000, [(t[i], t[i + 1]) for i in np.where(np.diff(t) > 1.0)[0]]


fig, axs = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
for ax, (path, name, col) in zip(axs, [("results/wireshark/fifo_rtt.csv", "FIFO", "#f47230"),
                                       ("results/wireshark/fqcodel_rtt.csv", "FQ-CoDel", "#257de0")]):
    t, r, gaps = load(path)
    m = t < 29.5          # the download's 30 s, before the freezes at its end
    ax.scatter(t[m], r[m], s=3, color=col, alpha=0.5, lw=0)
    med = np.median(r[m])
    ax.axhline(med, color=INK, lw=1, ls="--")
    ax.annotate(f"median {med:.0f} ms" if med >= 10 else f"median {med:.1f} ms", (29, med),
                xytext=(0, 6), textcoords="offset points", ha="right", fontsize=9.5, color=INK)
    for a, b in gaps:
        if a < 29.5:
            ax.axvspan(a, min(b, 29.5), color="#000000", alpha=0.06, lw=0)
            ax.text((a + min(b, 29.5)) / 2, 700, "VM froze", ha="center", fontsize=9, color=INK2)
    ax.set_xlim(0, 30); ax.set_ylim(0, 800)
    ax.set_xlabel("seconds since the download started")
    ax.set_title(f"{name}, limit 500   (p95 {np.percentile(r[m], 95):.0f} ms)" if name == "FIFO"
                 else f"{name}, limit 500   (p95 {np.percentile(r[m], 95):.1f} ms)")
axs[0].set_ylabel("TCP RTT seen at r1 (ms)")
fig.suptitle("W1  Wireshark: the download's TCP round trip is ~140× longer with FIFO",
             x=0.01, ha="left", fontweight="bold", fontsize=12)
fig.subplots_adjust(top=0.84)
fig.text(0.01, -0.03, "tcp.analysis.ack_rtt from the capture on r1 (both directions loaded): time from a data "
         "segment leaving r1 until its ACK returns to r1.\nIt therefore shows the ACKs waiting in r2's full upload "
         "queue; r1's own queue is measured separately by sojourn.py.", fontsize=8.5, color=INK2, va="top")
fig.savefig("results/wireshark/w1_rtt_fifo_vs_fqcodel.png")
print("saved results/wireshark/w1_rtt_fifo_vs_fqcodel.png")
