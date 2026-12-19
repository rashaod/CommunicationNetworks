#!/usr/bin/env python3
"""
Exact queueing delay (sojourn time) inside a router, from a tcpdump capture.

Capture on a router with:   r1 tcpdump -i any -s 128 -w captures/NAME_r1.pcap
With "-i any" every forwarded packet is seen twice: when it ARRIVES at the router
(packet type "host") and when it LEAVES (packet type "outgoing", taken after the
queue). Matching the two gives the time the packet spent inside the router, i.e.
the queueing delay. A packet that arrives but never leaves was dropped by the queue.

Only packets that leave through the BOTTLENECK are counted:
    r1: packets going to the home side (10.0.2.x hDst, 10.0.4.x hSink)   = download queue
    r2: packets going to the server side (10.0.1.x, 10.0.3.x, 10.0.5.x)  = upload queue

Usage (no root needed):
    python3 code/sojourn.py captures/fifo500_r1.pcap captures/fifo500_r2.pcap --out results/sojourn_fifo500
Writes  <out>_packets.csv  (one row per packet)
        <out>_summary.csv  (per router and traffic class: median / p95 / max, drops)
        <out>.png          (sojourn time over time, if matplotlib is installed)
"""
import argparse
import csv
import os
import statistics
import struct
import sys

HOME = ("10.0.2.", "10.0.4.")                       # behind r2
SERVER = ("10.0.1.", "10.0.3.", "10.0.5.")          # behind r1
LINKTYPE_SLL2 = 276
LINKTYPE_SLL = 113
PKT_OUTGOING = 4


def ip(b):
    return ".".join(str(x) for x in b)


def read_pcap(path):
    """Yield (time_s, pkttype, ip_packet_bytes) from a LINUX_SLL / SLL2 pcap."""
    with open(path, "rb") as f:
        gh = f.read(24)
        magic = gh[:4]
        if magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1"):
            end = "<"
        elif magic in (b"\xa1\xb2\xc3\xd4", b"\xa1\xb2\x3c\x4d"):
            end = ">"
        else:
            sys.exit(f"{path}: not a pcap file (pcapng? capture with tcpdump -w)")
        nano = magic in (b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d")
        linktype = struct.unpack(end + "I", gh[20:24])[0]
        if linktype not in (LINKTYPE_SLL2, LINKTYPE_SLL):
            sys.exit(f"{path}: link type {linktype}; capture with 'tcpdump -i any'")
        div = 1e9 if nano else 1e6
        while True:
            rh = f.read(16)
            if len(rh) < 16:
                return
            sec, frac, incl, _ = struct.unpack(end + "IIII", rh)
            data = f.read(incl)
            if linktype == LINKTYPE_SLL2:
                proto = struct.unpack(">H", data[0:2])[0]
                pkttype = data[10]
                payload = data[20:]
            else:
                pkttype = struct.unpack(">H", data[0:2])[0]
                proto = struct.unpack(">H", data[14:16])[0]
                payload = data[16:]
            if proto == 0x0800 and len(payload) >= 20:
                yield sec + frac / div, pkttype, payload


def classify(src, dst, proto, sport, dport):
    if proto == 1:
        return "ping"
    if 5201 in (sport, dport) or 5203 in (sport, dport):
        return "bulk (iperf3)"
    if 8000 in (sport, dport):
        return "short flows"
    return "other"


def packet_key(p):
    """Identify one IP packet: addresses, IP ID, protocol, and TCP seq / ICMP id+seq."""
    ihl = (p[0] & 0x0F) * 4
    proto = p[9]
    ipid = struct.unpack(">H", p[4:6])[0]
    src, dst = ip(p[12:16]), ip(p[16:20])
    sport = dport = 0
    extra = b""
    l4 = p[ihl:]
    if proto == 6 and len(l4) >= 8:
        sport, dport = struct.unpack(">HH", l4[0:4])
        extra = l4[4:8]                       # sequence number
    elif proto == 1 and len(l4) >= 8:
        extra = l4[0:1] + l4[4:8]             # type + id + seq
    return (src, dst, proto, ipid, sport, dport, extra), src, dst, proto, sport, dport


def analyse(path, router):
    """Return (rows, arrived_not_left) for one router capture."""
    to_bottleneck = HOME if router == "r1" else SERVER
    queue = "down" if router == "r1" else "up"
    arrivals = {}
    rows = []
    t0 = None
    for t, pkttype, p in read_pcap(path):
        if t0 is None:
            t0 = t
        key, src, dst, proto, sport, dport = packet_key(p)
        if not dst.startswith(to_bottleneck) or src.startswith(to_bottleneck):
            continue                          # not heading into this router's bottleneck
        if pkttype == PKT_OUTGOING:
            t_in = arrivals.pop(key, None)
            if t_in is not None:
                rows.append({"router": router, "queue": queue, "time_s": round(t_in - t0, 6),
                             "sojourn_ms": round((t - t_in) * 1000, 3),
                             "class": classify(src, dst, proto, sport, dport),
                             "src": src, "dst": dst, "size": struct.unpack(">H", p[2:4])[0]})
        else:
            arrivals[key] = t
    dropped = {}
    for key in arrivals:
        c = classify(key[0], key[1], key[2], key[4], key[5])
        dropped[c] = dropped.get(c, 0) + 1
    return rows, dropped


def p95(xs):
    return statistics.quantiles(xs, n=20)[18] if len(xs) >= 2 else xs[0]


def main():
    ap = argparse.ArgumentParser(description="Sojourn time inside the routers from tcpdump captures")
    ap.add_argument("pcaps", nargs="+", help="captures; the file name must contain _r1 or _r2")
    ap.add_argument("--out", required=True, help="output prefix, e.g. results/sojourn_fifo500")
    args = ap.parse_args()
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)

    all_rows, summary = [], []
    for path in args.pcaps:
        name = os.path.basename(path)
        router = "r1" if "_r1" in name else "r2" if "_r2" in name else None
        if router is None:
            sys.exit(f"{path}: name must contain _r1 or _r2")
        rows, dropped = analyse(path, router)
        all_rows += rows
        classes = sorted({r["class"] for r in rows} | set(dropped))
        for c in classes:
            xs = sorted(r["sojourn_ms"] for r in rows if r["class"] == c)
            line = {"router": router, "queue": rows[0]["queue"] if rows else "",
                    "class": c, "packets": len(xs), "dropped_or_unmatched": dropped.get(c, 0),
                    "median_ms": round(statistics.median(xs), 3) if xs else "",
                    "p95_ms": round(p95(xs), 3) if xs else "",
                    "max_ms": round(xs[-1], 3) if xs else ""}
            summary.append(line)

    with open(args.out + "_packets.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["router", "queue", "time_s", "sojourn_ms", "class",
                                          "src", "dst", "size"])
        w.writeheader()
        w.writerows(all_rows)
    with open(args.out + "_summary.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0].keys()) if summary else ["router"])
        w.writeheader()
        w.writerows(summary)

    print(f"{'router':6} {'queue':5} {'class':14} {'packets':>8} {'dropped':>8} "
          f"{'median ms':>10} {'p95 ms':>9} {'max ms':>9}")
    for s in summary:
        print(f"{s['router']:6} {s['queue']:5} {s['class']:14} {s['packets']:>8} "
              f"{s['dropped_or_unmatched']:>8} {str(s['median_ms']):>10} {str(s['p95_ms']):>9} "
              f"{str(s['max_ms']):>9}")
    print(f"saved {args.out}_packets.csv and {args.out}_summary.csv")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return
    fig, axes = plt.subplots(2, 1, figsize=(9, 6), sharex=True)
    for ax, router, title in ((axes[0], "r1", "Download queue (r1 → r2)"),
                              (axes[1], "r2", "Upload queue (r2 → r1)")):
        for c, color in (("bulk (iperf3)", "#E4572E"), ("ping", "#14A08C"),
                         ("short flows", "#3A5566"), ("other", "#B7C4CC")):
            pts = [(r["time_s"], r["sojourn_ms"]) for r in all_rows
                   if r["router"] == router and r["class"] == c]
            if pts:
                ax.scatter(*zip(*pts), s=4 if c != "ping" else 18, color=color, label=c,
                           alpha=0.6 if c != "ping" else 1)
        ax.set_title(title, loc="left", fontsize=11)
        ax.set_ylabel("time in router (ms)")
        ax.grid(alpha=0.3)
        if ax.get_legend_handles_labels()[0]:
            ax.legend(loc="upper right", fontsize=8, markerscale=2)
    axes[1].set_xlabel("time since capture start (s)")
    fig.suptitle(os.path.basename(args.out), fontsize=12)
    fig.tight_layout()
    fig.savefig(args.out + ".png", dpi=130)
    print(f"saved {args.out}.png")


if __name__ == "__main__":
    main()
