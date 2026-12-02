#!/usr/bin/env python3
"""
parse_trials.py - turn the raw logs of every trial into ONE CSV row per trial.

Owner: Layan Awawde (Group 10)

For each trial directory it reads:
  ping.txt        output of `ping -i 0.2 ...` (hProbe -> hDst)          -> RTT metrics
  fct.csv / fct.txt  flow completion times of the 100 KB short flows   -> FCT metrics
  iperf3.json     output of `iperf3 -c ... -t 30 -J` (hBulk -> hDst)   -> goodput
  tc_before.txt / tc_after.txt   output of `tc -s qdisc show dev <r1-eth>` -> drops, backlog
  meta.json (optional)  {"qdisc": "fq_codel", "limit": 100, "repeat": 3, "loaded": true}

If meta.json is missing, the condition is read from the directory name, e.g.
  fifo_limit100_rep3   fq_codel_l500_r1   baseline_rep2   baseline_fct_rep1

Usage:
  python3 parse_trials.py data/raw  -o data/results/trials.csv
  python3 parse_trials.py data/raw  -o trials.csv --warmup 2

Every metric that cannot be computed (missing file, empty log) is left empty
(NaN) instead of crashing, and a warning is printed, so one broken trial does
not stop the whole batch.
"""

import argparse
import csv
import io
import json
import math
import re
import sys
from pathlib import Path

import pandas as pd

PING_INTERVAL_S = 0.2   # ping -i 0.2 (fixed in the proposal)


def warn(msg):
    print(f"[warn] {msg}", file=sys.stderr)


def pct(series, q):
    """Percentile with linear interpolation; NaN for an empty series."""
    s = pd.Series(series, dtype="float64").dropna()
    return float(s.quantile(q)) if len(s) else math.nan


# --------------------------------------------------------------------------- #
# 1. ping  ->  RTT
# --------------------------------------------------------------------------- #
PING_LINE = re.compile(r"icmp_seq=(\d+).*?time[=<]([\d.]+)\s*ms")
PING_STATS = re.compile(r"(\d+) packets transmitted, (\d+) received")


def parse_ping(path, warmup_s=0.0, interval_s=PING_INTERVAL_S):
    """Return dict with RTT metrics (ms) from a Linux ping output file.

    Samples sent during the first `warmup_s` seconds are dropped, because the
    bulk TCP flow is still in slow start then and the queue is not yet full.
    The send time of a sample is estimated as (icmp_seq - 1) * interval.
    """
    out = {"rtt_n": 0, "rtt_median_ms": math.nan, "rtt_p95_ms": math.nan,
           "rtt_mean_ms": math.nan, "rtt_std_ms": math.nan,
           "rtt_min_ms": math.nan, "rtt_max_ms": math.nan, "ping_loss_pct": math.nan}
    if path is None or not path.exists():
        warn(f"no ping file in {path.parent if path else '?'}")
        return out

    seqs, rtts = [], []
    transmitted = received = None
    for line in path.read_text(errors="replace").splitlines():
        m = PING_LINE.search(line)
        if m:
            seqs.append(int(m.group(1)))
            rtts.append(float(m.group(2)))
            continue
        m = PING_STATS.search(line)
        if m:
            transmitted, received = int(m.group(1)), int(m.group(2))

    if not rtts:
        warn(f"{path}: no RTT samples found")
        return out

    df = pd.DataFrame({"seq": seqs, "rtt": rtts})
    df = df[(df["seq"] - 1) * interval_s >= warmup_s]
    r = df["rtt"]
    out.update({
        "rtt_n": int(len(r)),
        "rtt_median_ms": float(r.median()),
        "rtt_p95_ms": pct(r, 0.95),
        "rtt_mean_ms": float(r.mean()),
        "rtt_std_ms": float(r.std(ddof=1)) if len(r) > 1 else 0.0,
        "rtt_min_ms": float(r.min()),
        "rtt_max_ms": float(r.max()),
    })
    # Loss: prefer ping's own summary line; otherwise infer from sequence gaps.
    if transmitted:
        out["ping_loss_pct"] = 100.0 * (transmitted - received) / transmitted
    else:
        expected = max(seqs) - min(seqs) + 1
        out["ping_loss_pct"] = 100.0 * (expected - len(set(seqs))) / expected
    return out


# --------------------------------------------------------------------------- #
# 2. short flows  ->  FCT
# --------------------------------------------------------------------------- #
FAIL_WORDS = ("fail", "timeout", "timed out", "error", "refused")


def _to_ms(value, unit):
    return value * 1000.0 if unit == "s" else value


def parse_fct(path, warmup_s=0.0, duration_s=None):
    """Return dict with FCT metrics (ms) for the 100 KB short flows.

    Accepted formats (whichever Mohammad's short-flow script writes):
      * CSV with a header that has a column containing 'fct' (e.g. fct_ms, fct_s,
        fct). Unit is taken from the suffix (_ms / _s); with no suffix, values
        < 60 are treated as seconds (curl's %{time_total}) and larger as ms.
        An optional 'status'/'ok' column marks failed flows.
      * Plain text: one number per line (seconds, as printed by
        curl -w '%{time_total}'), lines containing FAIL/timeout = failed flow.
    """
    out = {"fct_n": 0, "fct_failed": 0, "fct_median_ms": math.nan,
           "fct_p95_ms": math.nan, "fct_mean_ms": math.nan, "fct_max_ms": math.nan}
    if path is None or not path.exists():
        return out

    text = path.read_text(errors="replace")
    values, failed = [], 0
    first = text.lstrip().splitlines()[0] if text.strip() else ""

    if "fct" in first.lower() and ("," in first or "\t" in first):
        reader = csv.DictReader(io.StringIO(text), dialect=csv.Sniffer().sniff(first))
        col = next(c for c in reader.fieldnames if "fct" in c.lower())
        unit = "ms" if col.lower().endswith("ms") else ("s" if col.lower().endswith("_s") or col.lower().endswith("sec") else None)
        status_col = next((c for c in reader.fieldnames if c.lower() in ("status", "ok", "success")), None)
        start_col = next((c for c in reader.fieldnames if c.lower() in ("start_s", "start", "t_start")), None)
        for row in reader:
            # keep only flows that started while the bulk download was running
            if start_col and (row.get(start_col) or "").strip():
                t0 = float(row[start_col])
                if t0 < warmup_s or (duration_s and t0 >= duration_s):
                    continue
            raw = (row.get(col) or "").strip()
            st = (row.get(status_col) or "").strip().lower() if status_col else ""
            if st in ("0", "false", "fail", "failed", "timeout", "error") or not raw:
                failed += 1
                continue
            try:
                v = float(raw)
            except ValueError:
                failed += 1
                continue
            u = unit or ("s" if v < 60 else "ms")
            values.append(_to_ms(v, u))
    else:
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if any(w in line.lower() for w in FAIL_WORDS):
                failed += 1
                continue
            nums = re.findall(r"[-+]?\d*\.?\d+", line)
            if not nums:
                continue
            v = float(nums[-1])          # last number on the line = the FCT
            unit = "ms" if "ms" in line.lower() else ("s" if v < 60 else "ms")
            values.append(_to_ms(v, unit))

    s = pd.Series(values, dtype="float64")
    out["fct_n"] = int(len(s))
    out["fct_failed"] = failed
    if len(s):
        out.update({"fct_median_ms": float(s.median()), "fct_p95_ms": pct(s, 0.95),
                    "fct_mean_ms": float(s.mean()), "fct_max_ms": float(s.max())})
    return out


# --------------------------------------------------------------------------- #
# 3. iperf3 JSON  ->  goodput
# --------------------------------------------------------------------------- #
def parse_iperf3(path, warmup_s=0.0):
    """Goodput = bytes delivered to the receiver / time (Mbps).

    `goodput_mbps` is iperf3's own receiver-side average over the whole test.
    `goodput_steady_mbps` averages the per-second intervals after the warm-up.
    """
    out = {"goodput_mbps": math.nan, "goodput_steady_mbps": math.nan,
           "sender_mbps": math.nan, "tcp_retransmits": math.nan, "iperf_duration_s": math.nan}
    if path is None or not path.exists():
        warn(f"no iperf3 json in {path.parent if path else '?'}")
        return out
    try:
        j = json.loads(path.read_text(errors="replace"))
    except json.JSONDecodeError as e:
        warn(f"{path}: bad JSON ({e})")
        return out
    if "error" in j:
        warn(f"{path}: iperf3 reported error: {j['error']}")

    end = j.get("end", {})
    recv = end.get("sum_received", {})
    sent = end.get("sum_sent", {})
    if recv.get("bits_per_second") is not None:
        out["goodput_mbps"] = recv["bits_per_second"] / 1e6
        out["iperf_duration_s"] = recv.get("seconds", math.nan)
    if sent.get("bits_per_second") is not None:
        out["sender_mbps"] = sent["bits_per_second"] / 1e6
    if sent.get("retransmits") is not None:
        out["tcp_retransmits"] = sent["retransmits"]

    steady = [iv["sum"]["bits_per_second"] for iv in j.get("intervals", [])
              if iv.get("sum", {}).get("start", 0) >= warmup_s]
    if steady:
        out["goodput_steady_mbps"] = sum(steady) / len(steady) / 1e6
    return out


# --------------------------------------------------------------------------- #
# 4. tc -s qdisc  ->  drops / backlog
# --------------------------------------------------------------------------- #
TC_SENT = re.compile(r"Sent (\d+) bytes (\d+) pkt \(dropped (\d+), overlimits (\d+) requeues (\d+)\)")
TC_BACKLOG = re.compile(r"backlog (\S+?)b? (\d+)p")


def _parse_tc_block(text, kind):
    """Counters of the first qdisc of type `kind` (pfifo / fq_codel) in the text."""
    blocks = re.split(r"\n(?=qdisc )", "\n" + text)
    for b in blocks:
        b = b.strip()
        if not b.startswith(f"qdisc {kind} "):
            continue
        res = {}
        m = TC_SENT.search(b)
        if m:
            res.update(sent_bytes=int(m.group(1)), sent_pkts=int(m.group(2)),
                       dropped=int(m.group(3)), overlimits=int(m.group(4)))
        m = TC_BACKLOG.search(b)
        if m:
            res["backlog_pkts"] = int(m.group(2))
        for key in ("drop_overlimit", "ecn_mark", "new_flow_count"):
            m = re.search(rf"{key} (\d+)", b)
            if m:
                res[key] = int(m.group(1))
        m = re.search(r"maxpacket (\d+)", b)
        if m:
            res["maxpacket"] = int(m.group(1))
        return res
    return {}


def parse_tc(before, after, qdisc):
    """Difference after - before of the leaf qdisc counters."""
    out = {"qdisc_dropped": math.nan, "qdisc_sent_pkts": math.nan,
           "qdisc_drop_pct": math.nan, "qdisc_overlimits": math.nan,
           "qdisc_backlog_end_pkts": math.nan}
    if after is None or not after.exists():
        return out
    if qdisc in ("fifo", "pfifo", "droptail"):
        kinds = ["pfifo", "bfifo"]
    elif qdisc == "fq_codel":
        kinds = ["fq_codel"]
    else:                                   # baseline: whatever leaf is installed
        kinds = ["fq_codel", "pfifo", "bfifo"]
    text_after = after.read_text(errors="replace")
    kind = next((k for k in kinds if _parse_tc_block(text_after, k)), kinds[0])
    a = _parse_tc_block(text_after, kind)
    b = _parse_tc_block(before.read_text(errors="replace"), kind) if before and before.exists() else {}
    if not a:
        warn(f"{after}: no '{kind}' qdisc found")
        return out
    d = lambda k: a.get(k, 0) - b.get(k, 0) if k in a else math.nan
    out["qdisc_dropped"] = d("dropped")
    out["qdisc_sent_pkts"] = d("sent_pkts")
    out["qdisc_overlimits"] = d("overlimits")
    out["qdisc_backlog_end_pkts"] = a.get("backlog_pkts", math.nan)
    tot = out["qdisc_dropped"] + out["qdisc_sent_pkts"]
    if tot and not math.isnan(tot):
        out["qdisc_drop_pct"] = 100.0 * out["qdisc_dropped"] / tot
    if "drop_overlimit" in a:
        out["fqc_drop_overlimit"] = d("drop_overlimit")
    return out


# --------------------------------------------------------------------------- #
# trial discovery
# --------------------------------------------------------------------------- #
NAME_RE = re.compile(
    r"(?P<qdisc>fq_?codel|fqcodel|pfifo|fifo|droptail|baseline)"
    r"(?:[_-]?(?:limit|lim|l)(?P<limit>\d+))?"
    r"(?:[_-]?(?:rep|r|run|trial)(?P<rep>\d+))?", re.I)


def find_file(d, *names):
    for n in names:
        hits = sorted(d.glob(n))
        if hits:
            return hits[0]
    return None


def trial_meta(d):
    meta = {}
    mf = d / "meta.json"
    if mf.exists():
        try:
            meta = json.loads(mf.read_text())
        except json.JSONDecodeError:
            warn(f"{mf}: bad JSON, using directory name")
    m = NAME_RE.search(d.name)
    q = (meta.get("qdisc") or (m.group("qdisc") if m else "unknown")).lower()
    q = {"fqcodel": "fq_codel", "fq_codel": "fq_codel", "fqc": "fq_codel",
         "pfifo": "fifo", "droptail": "fifo"}.get(q.replace("-", "_"), q)
    limit = meta.get("limit", int(m.group("limit")) if m and m.group("limit") else None)
    rep = meta.get("repeat", int(m.group("rep")) if m and m.group("rep") else None)
    loaded = meta.get("loaded", q != "baseline")
    return {"trial": d.name, "qdisc": q, "limit": limit, "repeat": rep, "loaded": loaded,
            "duration_s": meta.get("duration_s")}


def is_trial_dir(d):
    return d.is_dir() and any((d / f).exists() or list(d.glob(f)) for f in
                              ("ping*.txt", "iperf3*.json", "fct*", "meta.json"))


def parse_trial(d, warmup_s):
    row = trial_meta(d)
    row.update(parse_ping(find_file(d, "ping.txt", "ping*.txt", "ping*.log"), warmup_s))
    row.update(parse_fct(find_file(d, "fct.csv", "fct*.csv", "fct*.txt", "fct*.log",
                                   "short_flows*"), warmup_s, row.get("duration_s")))
    row.update(parse_iperf3(find_file(d, "iperf3.json", "iperf*.json"), warmup_s)
               if row["loaded"] else {})
    row.update(parse_tc(find_file(d, "tc_before.txt", "tc*before*"),
                        find_file(d, "tc_after.txt", "tc*after*"), row["qdisc"]))
    return row


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("raw_dir", type=Path, help="folder that contains one sub-folder per trial")
    ap.add_argument("-o", "--out", type=Path, default=Path("trials.csv"))
    ap.add_argument("--warmup", type=float, default=2.0,
                    help="seconds at the start of each trial to ignore (default 2)")
    a = ap.parse_args(argv)

    dirs = sorted(d for d in a.raw_dir.rglob("*") if is_trial_dir(d))
    if is_trial_dir(a.raw_dir):
        dirs.insert(0, a.raw_dir)
    if not dirs:
        sys.exit(f"no trial folders found under {a.raw_dir}")

    rows = [parse_trial(d, a.warmup) for d in dirs]
    df = pd.DataFrame(rows)

    # RTT inflation over the unloaded baseline (median of baseline trials).
    base = df.loc[df["qdisc"] == "baseline", "rtt_median_ms"].dropna()
    if len(base):
        df["rtt_inflation_ms"] = df["rtt_median_ms"] - base.median()
    else:
        warn("no baseline trial found; rtt_inflation_ms not computed")

    df = df.sort_values(["qdisc", "limit", "repeat"], na_position="first")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(a.out, index=False, float_format="%.3f")
    print(f"parsed {len(df)} trials -> {a.out}")


if __name__ == "__main__":
    main()
