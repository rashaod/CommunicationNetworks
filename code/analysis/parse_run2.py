#!/usr/bin/env python3
"""
parse_run2.py - one row per trial from the run-2 folders (data/run2/...).

Owner: Mohammad (Group 10). Replaces parse_trials.py for run 2; run 1 (data/<old names>)
is left out on purpose: its 1 MB / 10 MB probe flows filled the link by themselves.

Folder name:  <qdisc>_L<limit>_<dir>_<bulk>_<dest>_f<sizes>[_R<rate>]_r<repeat>
              e.g. fifo_L500_down_cont_hDst_f10-100_r1, fq_codel_L500_down_cont_hDst_f10-100_R5_r2

What it computes per trial
  RTT      ping hProbe -> hDst (every 0.2 s), only while the bulk transfer runs, skipping
           its first 2 s (TCP slow start) when the transfer lasts longer than 6 s.
           Baseline trials ("none"): every ping.
  loss     ping packets that never came back (icmp_seq gaps), in the same window
  FCT      per probe size: median / p95 / count / failures, from fct.csv
  goodput  iperf3 (Mbps); for "both" also the reverse direction
  drops    leaf qdisc drops on r1-eth1 (down) and r2-eth0 (up), from tc_after.txt
  backlog  median queue length (packets) and estimated delay (ms) from queue_*.csv,
           in the same window as RTT

Usage (repo root):
  python3 code/analysis/parse_run2.py data/run2 -o results/run2/trials.csv
"""
import argparse, csv, json, re, statistics as st, sys
from pathlib import Path

NAME = re.compile(r"^(?P<qdisc>fifo|codel|fq_codel|pie)_L(?P<limit>\d+)_(?P<direction>down|up|both|none)_"
                  r"(?P<bulk>cont|\d+[KMG]?)_(?P<dest>hDst|hSink|hLocal)_f(?P<sizes>[\d-]+)"
                  r"(?:_R(?P<rate>[\d.]+))?_r(?P<repeat>\d+)$")
PING = re.compile(r"^\[(\d+\.\d+)\].*icmp_seq=(\d+).*time=([\d.]+) ms")
SECTION = re.compile(r"^### (down|up)")
SENT = re.compile(r"Sent (\d+) bytes (\d+) pkt \(dropped (\d+)")
WARMUP_S = 2.0


def pct(xs, p):
    """Percentile with linear interpolation (same as numpy's default)."""
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def read_ping(path):
    out = []
    for line in open(path):
        m = PING.match(line)
        if m:
            out.append((float(m.group(1)), int(m.group(2)), float(m.group(3))))
    return out


def read_iperf(path):
    """Returns start time (epoch s), duration (s), goodput (Mbps), reverse goodput, retransmits."""
    try:
        d = json.load(open(path))
        end = d["end"]
        rev = end.get("sum_received_bidir_reverse", {}).get("bits_per_second")
        return dict(start=float(d["start"]["timestamp"]["timesecs"]),
                    dur=float(end["sum_received"]["seconds"]),
                    goodput=end["sum_received"]["bits_per_second"] / 1e6,
                    goodput_rev=rev / 1e6 if rev else None,
                    retrans=end["sum_sent"].get("retransmits"),
                    error=d.get("error"))
    except (OSError, ValueError, KeyError):
        return None


def read_tc(path):
    """Leaf-qdisc totals per direction. Each section has htb first, then the leaf."""
    res, sec, seen = {}, None, 0
    for line in open(path):
        m = SECTION.match(line)
        if m:
            sec, seen = m.group(1), 0
            continue
        m = SENT.search(line)
        if m and sec:
            seen += 1
            if seen == 2:  # leaf qdisc (pfifo / codel / fq_codel)
                res[sec] = dict(bytes=int(m.group(1)), pkts=int(m.group(2)), drops=int(m.group(3)))
    return res


def read_queue(path, t0, t1):
    """Median backlog (packets) and estimated delay (ms) between t0 and t1 seconds after
    the monitor started. The monitor starts about 8 s before the bulk transfer."""
    b, s = [], []
    try:
        for r in csv.DictReader(open(path)):
            t = float(r["time_s"])
            if t0 <= t <= t1:
                b.append(int(r["backlog_pkts"]))
                s.append(float(r["sojourn_est_ms"]))
    except OSError:
        pass
    return (st.median(b) if b else None, st.median(s) if s else None, max(b) if b else None)


def parse_trial(d: Path):
    m = NAME.match(d.name)
    if not m:
        return None
    g = m.groupdict()
    row = dict(trial=d.name, qdisc=g["qdisc"], limit=int(g["limit"]), direction=g["direction"],
               bulk=g["bulk"], dest=g["dest"], probe_sizes=g["sizes"],
               rate_mbit=float(g["rate"]) if g["rate"] else 10.0, repeat=int(g["repeat"]))

    pings = read_ping(d / "ping.txt")
    ip = read_iperf(d / "iperf3.json") if g["direction"] != "none" else None
    if ip:
        # iperf3 stores its start time in whole seconds only; run_trial.py starts the bulk
        # 5 s after the ping, so the first ping's timestamp + 5 s is the more precise start.
        if pings:
            ip["start"] = pings[0][0] + 5.0
        skip = WARMUP_S if ip["dur"] > 6 else 0.0
        w0, w1 = ip["start"] + skip, ip["start"] + ip["dur"]
        row.update(goodput_mbps=ip["goodput"], goodput_rev_mbps=ip["goodput_rev"],
                   retransmits=ip["retrans"], bulk_s=ip["dur"], iperf_error=ip["error"] or "")
    else:
        w0, w1 = float("-inf"), float("inf")
    # VM freezes: the whole VM sometimes stops for seconds (CPU starved by Windows). Ping
    # then sends nothing, so a freeze shows as a gap between consecutive ping timestamps.
    gaps = [b[0] - a[0] for a, b in zip(pings, pings[1:])]
    row["max_ping_gap_s"] = max(gaps) if gaps else None
    row["freeze_s"] = sum(g for g in gaps if g > 1.0)
    freezes = [(a[0], b[0]) for a, b in zip(pings, pings[1:]) if b[0] - a[0] > 1.0]
    if ip:
        fb = sum(max(0.0, min(b, w1) - max(a, ip["start"])) for a, b in freezes)
        row["freeze_in_bulk_s"] = fb
        # goodput and transfer time include the frozen seconds, so they only count when
        # the VM did not freeze during the transfer
        row["timing_ok"] = fb < 1.0
    # a ping that was in flight during a freeze carries the frozen seconds in its RTT:
    # it was sent at (reply time - RTT), so drop it if that interval overlaps a freeze
    def in_freeze(p):
        sent = p[0] - p[2] / 1000
        return any(sent < fz1 and p[0] > fz0 for fz0, fz1 in freezes)
    row["pings_frozen"] = sum(in_freeze(p) for p in pings)
    win = [p for p in pings if w0 <= p[0] <= w1 and not in_freeze(p)]
    rtts = [p[2] for p in win]
    row["rtt_n"] = len(rtts)
    row["rtt_median_ms"] = pct(rtts, 50)
    row["rtt_p95_ms"] = pct(rtts, 95)
    row["rtt_mean_ms"] = st.mean(rtts) if rtts else None
    if win:
        sent = win[-1][1] - win[0][1] + 1
        row["ping_loss_pct"] = 100 * (sent - len(win)) / sent
    # the 5 s before the bulk starts = this trial's own idle RTT
    if ip:
        idle = [p[2] for p in pings if ip["start"] - 4.5 <= p[0] < ip["start"] - 0.5]
        row["rtt_idle_median_ms"] = pct(idle, 50)

    # FCT per probe size (only flows started while the bulk was running, for E3's short bulks)
    try:
        flows = list(csv.DictReader(open(d / "fct.csv")))
    except OSError:
        flows = []
    limit_s = ip["dur"] if ip else float("inf")
    # the client starts right after the bulk, i.e. about 5 s after the first ping
    c0 = pings[0][0] + 5.0 if pings else 0.0

    def frozen(f):
        a = c0 + float(f["start_s"])
        b = a + (float(f["fct_ms"]) / 1000 if f["fct_ms"] else 0)
        return any(a < fz1 and b > fz0 for fz0, fz1 in freezes)

    for size in sorted({int(f["size_kb"]) for f in flows}):
        fs = [f for f in flows if int(f["size_kb"]) == size and float(f["start_s"]) <= limit_s]
        row[f"fct{size}_frozen"] = sum(frozen(f) for f in fs)
        fs = [f for f in fs if not frozen(f)]
        ok = [float(f["fct_ms"]) for f in fs if not f["error"] and f["fct_ms"]]
        row[f"fct{size}_n"] = len(ok)
        row[f"fct{size}_fail"] = len(fs) - len(ok)
        row[f"fct{size}_median_ms"] = pct(ok, 50)
        row[f"fct{size}_p95_ms"] = pct(ok, 95)

    tc = read_tc(d / "tc_after.txt")
    for sec in ("down", "up"):
        if sec in tc:
            row[f"drops_{sec}"] = tc[sec]["drops"]
            row[f"sent_pkts_{sec}"] = tc[sec]["pkts"]

    # queue window in monitor time: bulk starts ~8 s after the monitor (3 s + 5 s sleeps)
    if ip:
        q0, q1 = 8 + (WARMUP_S if ip["dur"] > 6 else 0), 8 + ip["dur"]
    else:
        q0, q1 = 0, 1e9
    for sec in ("down", "up"):
        b, s, mx = read_queue(d / f"queue_{sec}.csv", q0, q1)
        row[f"backlog_{sec}_median_pkts"] = b
        row[f"backlog_{sec}_max_pkts"] = mx
        row[f"qdelay_{sec}_est_ms"] = s
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("datadir", nargs="?", default="data/run2")
    ap.add_argument("-o", "--out", default="results/run2/trials.csv")
    ap.add_argument("--keep-rate", nargs="*", type=float, default=[5, 10, 20],
                    help="link speeds to keep (50 Mbps is left out: the VM could not shape it)")
    a = ap.parse_args()
    rows, skipped = [], []
    for d in sorted(Path(a.datadir).iterdir()):
        if not d.is_dir():
            continue
        r = parse_trial(d)
        if r is None:
            skipped.append(d.name)
        elif r["rate_mbit"] in a.keep_rate:
            rows.append(r)
        else:
            skipped.append(d.name + " (rate)")
    cols = []
    for r in rows:
        cols += [k for k in r if k not in cols]
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()})
    print(f"{len(rows)} trials -> {a.out}; skipped {len(skipped)}", file=sys.stderr)


if __name__ == "__main__":
    main()
