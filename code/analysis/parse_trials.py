#!/usr/bin/env python3
"""
parse_trials.py - turn the raw logs of every trial into ONE CSV row per trial.

Owner: Layan Awawde (Group 10)

For each trial directory (as written by code/run_trial.py) it reads:
  ping.txt        `ping -i 0.2 -D 10.0.2.1` on hProbe                   -> RTT metrics
  fct.csv         short_flows.py client (start_s,fct_ms,bytes,error)   -> FCT metrics
  short_flows.csv run_trial.py loop (t_start,duration_S)               -> FCT metrics
  iperf3.json     `iperf3 -c 10.0.2.1 -p 5201 -t 30 -J` on hBulk       -> goodput
  tc_before.txt / tc_after.txt   `tc -s qdisc show dev r1-eth1`        -> drops, backlog
  queue*.csv      queue monitor (planned)                              -> backlog, sojourn
  meta.json (optional)  {"qdisc": "fq_codel", "limit": 100, "repeat": 3, "loaded": true}

If meta.json is missing, the condition is read from the directory name, e.g.
  fifo_L100_r3   fq_codel_L500_r1   codel_L50_r2   (run_trial.py)
  fifo_limit100_rep3   baseline_rep2                (old netns bench data)

Usage (from the repo root, after run_trial.py wrote data/<qdisc>_L<limit>_r<run>/):
  python3 code/analysis/parse_trials.py data -o results/trials.csv
data/bench_netns, data/prelim and data/results are skipped (see --exclude).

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
PING_LINE = re.compile(r"(?:\[(\d+\.\d+)\]\s*)?.*?icmp_seq=(\d+).*?time[=<]([\d.]+)\s*ms")
PING_STATS = re.compile(r"(\d+) packets transmitted, (\d+) received")


def parse_ping(path, warmup_s=0.0, interval_s=PING_INTERVAL_S, load_window=None):
    """Return dict with RTT metrics (ms) from a Linux ping output file.

    With `ping -D` (Rasha's run_trial.py) every line starts with a Unix
    timestamp [1796209412.123456]. If `load_window` = (t_start, t_end) of the
    bulk download is known (from iperf3.json), only samples sent between
    t_start + warmup_s and t_end are used for the loaded RTT, and samples sent
    BEFORE the download started give the idle RTT of the same trial
    (`rtt_idle_median_ms`; run_trial.py pings 5 s before iperf3 starts).

    Without timestamps the send time is estimated as (icmp_seq - 1) * interval
    and samples of the first `warmup_s` seconds are dropped (TCP slow start,
    queue not yet full).
    """
    out = {"rtt_n": 0, "rtt_median_ms": math.nan, "rtt_p95_ms": math.nan,
           "rtt_mean_ms": math.nan, "rtt_std_ms": math.nan,
           "rtt_min_ms": math.nan, "rtt_max_ms": math.nan, "ping_loss_pct": math.nan,
           "rtt_idle_median_ms": math.nan}
    if path is None or not path.exists():
        warn(f"no ping file in {path.parent if path else '?'}")
        return out

    seqs, rtts, stamps = [], [], []
    transmitted = received = None
    for line in path.read_text(errors="replace").splitlines():
        m = PING_LINE.search(line)
        if m:
            stamps.append(float(m.group(1)) if m.group(1) else math.nan)
            seqs.append(int(m.group(2)))
            rtts.append(float(m.group(3)))
            continue
        m = PING_STATS.search(line)
        if m:
            transmitted, received = int(m.group(1)), int(m.group(2))

    if not rtts:
        warn(f"{path}: no RTT samples found")
        return out

    df = pd.DataFrame({"seq": seqs, "rtt": rtts, "ts": stamps})
    windowed = load_window is not None and df["ts"].notna().all()
    if windowed:
        t0, t1 = load_window
        df["sent"] = df["ts"] - df["rtt"] / 1000.0      # -D prints the receive time
        idle = df[df["sent"] < t0]["rtt"]
        if len(idle):
            out["rtt_idle_median_ms"] = float(idle.median())
        df = df[(df["sent"] >= t0 + warmup_s) & (df["sent"] < t1)]
    else:
        df = df[(df["seq"] - 1) * interval_s >= warmup_s]
    if df.empty:
        warn(f"{path}: no RTT samples inside the load window")
        return out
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
    # Loss: inside the load window -> sequence gaps of the window; otherwise
    # ping's own summary line (missing when ping is killed, as in
    # run_trial.py) or sequence gaps of the whole file.
    s = df["seq"]
    if transmitted and not windowed:
        out["ping_loss_pct"] = 100.0 * (transmitted - received) / transmitted
    else:
        expected = s.max() - s.min() + 1
        out["ping_loss_pct"] = 100.0 * (expected - s.nunique()) / expected
    return out


# --------------------------------------------------------------------------- #
# 2. short flows  ->  FCT
# --------------------------------------------------------------------------- #
FAIL_WORDS = ("fail", "timeout", "timed out", "error", "refused")


def _to_ms(value, unit):
    return value * 1000.0 if unit == "s" else value


def parse_fct(path, warmup_s=0.0, duration_s=None, load_start=None):
    """Return dict with FCT metrics (ms) for the 100 KB short flows.

    Accepted formats:
      * Mohammad's short_flows.py client (fct.csv):
            start_s,fct_ms,bytes,error
        start_s is relative to the start of the client; a non-empty `error`
        or bytes == 0 marks a failed flow (its fct_ms is the time until it gave up).
      * Rasha's run_trial.py loop (short_flows.csv):
            t_start,duration_S
        t_start is a Unix timestamp, duration in seconds (iperf3 -n 100k).
        With `load_start` (iperf3 start time) it is turned into seconds since
        the download started.
      * Any CSV with a column containing 'fct' or 'duration'. Unit from the
        suffix (_ms / _s); with no suffix, values < 60 are seconds. Optional
        'status'/'ok' column marks failed flows.
      * Plain text: one number per line (seconds, as printed by
        curl -w '%{time_total}'), lines containing FAIL/timeout = failed flow.

    Only flows that started in [warmup_s, duration_s) after the download
    started are kept.
    """
    out = {"fct_n": 0, "fct_failed": 0, "fct_median_ms": math.nan,
           "fct_p95_ms": math.nan, "fct_mean_ms": math.nan, "fct_max_ms": math.nan}
    if path is None or not path.exists():
        return out

    text = path.read_text(errors="replace")
    values, failed = [], 0
    first = text.lstrip().splitlines()[0] if text.strip() else ""
    header = first.lower()

    if ("fct" in header or "duration" in header) and ("," in first or "\t" in first):
        reader = csv.DictReader(io.StringIO(text.lstrip()), dialect=csv.Sniffer().sniff(first))
        cols = {c.lower().strip(): c for c in reader.fieldnames}
        key = next((c for c in cols if "fct" in c), None) or next(c for c in cols if "duration" in c)
        col = cols[key]
        unit = "ms" if key.endswith("ms") else ("s" if key.endswith(("_s", "sec")) else None)
        status_col = next((cols[c] for c in cols if c in ("status", "ok", "success")), None)
        error_col = cols.get("error")
        bytes_col = cols.get("bytes")
        start_col = next((cols[c] for c in ("start_s", "start", "t_start") if c in cols), None)
        for row in reader:
            # keep only flows that started while the bulk download was running
            if start_col and (row.get(start_col) or "").strip():
                t0 = float(row[start_col])
                if t0 > 1e9:                    # Unix timestamp (run_trial.py)
                    if load_start is None:
                        load_start = t0         # no iperf3 time: first flow = start
                    t0 -= load_start
                if t0 < warmup_s or (duration_s and t0 >= duration_s):
                    continue
            raw = (row.get(col) or "").strip()
            st = (row.get(status_col) or "").strip().lower() if status_col else ""
            err = (row.get(error_col) or "").strip() if error_col else ""
            nbytes = (row.get(bytes_col) or "").strip() if bytes_col else ""
            if (st in ("0", "false", "fail", "failed", "timeout", "error") or not raw
                    or err or nbytes == "0"):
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


def iperf3_window(path):
    """(t_start, t_end) of the bulk download as Unix time, or None.

    iperf3 -J stores the start time in whole seconds (start.timestamp.timesecs),
    so the window is accurate to about 1 s; the warm-up covers that.
    """
    if path is None or not path.exists():
        return None
    try:
        j = json.loads(path.read_text(errors="replace"))
        t0 = float(j["start"]["timestamp"]["timesecs"])
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None
    dur = (j.get("end", {}).get("sum_received", {}).get("seconds")
           or j["start"].get("test_start", {}).get("duration") or 30)
    return t0, t0 + float(dur)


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
    elif qdisc in ("fq_codel", "codel", "pie"):
        kinds = [qdisc]
    else:                                   # baseline: whatever leaf is installed
        kinds = ["fq_codel", "codel", "pie", "pfifo", "bfifo"]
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
# run_trial.py names a folder  data/<qdisc>_L<limit>_r<run>,  e.g. fq_codel_L500_r3
NAME_RE = re.compile(
    r"(?P<qdisc>fq_?codel|fqcodel|codel|pie|pfifo|fifo|droptail|baseline)"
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
    # A trial folder has at least a ping log, an iperf3 log, tc_after or meta.json.
    # (data/prelim only has loose fct_*.csv + screenshots, so it is not a trial.)
    return d.is_dir() and any(list(d.glob(f)) for f in
                              ("ping*.txt", "iperf3*.json", "tc*after*", "meta.json"))


# Folders under data/ that are not part of the real batch.
DEFAULT_EXCLUDE = ("bench_netns", "prelim", "results")


def parse_trial(d, warmup_s):
    row = trial_meta(d)
    iperf = find_file(d, "iperf3.json", "iperf*.json")
    window = iperf3_window(iperf) if row["loaded"] else None
    row.update(parse_ping(find_file(d, "ping.txt", "ping*.txt", "ping*.log"), warmup_s,
                          load_window=window))
    duration = row.get("duration_s") or (window[1] - window[0] if window else None)
    row.update(parse_fct(find_file(d, "fct.csv", "fct*.csv", "short_flows*.csv",
                                   "fct*.txt", "fct*.log", "short_flows*"),
                         warmup_s, duration, load_start=window[0] if window else None))
    row.update(parse_iperf3(iperf, warmup_s) if row["loaded"] else {})
    row.update(parse_tc(find_file(d, "tc_before.txt", "tc*before*"),
                        find_file(d, "tc_after.txt", "tc*after*"), row["qdisc"]))
    row.update(parse_queue_monitor(find_file(d, "queue*.csv", "qmon*.csv", "tc_monitor*.csv")))
    return row


# --------------------------------------------------------------------------- #
# 5. queue monitor (planned, NEXT_STEPS.md: tc -s qdisc every 0.1 s -> CSV)
# --------------------------------------------------------------------------- #
LINK_BPS = 10e6   # 10 Mbps bottleneck (network.py RATE)


def parse_queue_monitor(path):
    """Mean/max backlog and estimated queueing delay from the queue-monitor CSV.

    The format is not fixed yet; columns are found by name: one with 'backlog'
    and 'b'/'byte' (bytes), one with 'backlog' and 'p'/'pkt' (packets),
    one with 'drop' (cumulative drops). Sojourn estimate = backlog bytes * 8 / 10 Mbps.
    """
    if path is None or not path.exists():
        return {}
    try:
        q = pd.read_csv(path)
    except Exception as e:  # empty / broken file
        warn(f"{path}: cannot read queue monitor ({e})")
        return {}
    cols = {c.lower().strip(): c for c in q.columns}
    pick = lambda pred: next((cols[c] for c in cols if pred(c)), None)
    b = pick(lambda c: "backlog" in c and ("byte" in c or c.endswith("_b")))
    p = pick(lambda c: "backlog" in c and ("pkt" in c or "packet" in c or c.endswith("_p")))
    dr = pick(lambda c: "drop" in c)
    out = {}
    if b:
        out.update(q_backlog_mean_bytes=float(q[b].mean()), q_backlog_max_bytes=float(q[b].max()),
                   q_sojourn_est_ms=float(q[b].mean()) * 8 / LINK_BPS * 1000)
    if p:
        out.update(q_backlog_mean_pkts=float(q[p].mean()), q_backlog_max_pkts=float(q[p].max()))
    if dr and len(q):
        out["q_drops"] = float(q[dr].iloc[-1] - q[dr].iloc[0])
    if not out:
        warn(f"{path}: no backlog/drop columns recognised in {list(q.columns)}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("raw_dir", type=Path, help="folder that contains one sub-folder per trial")
    ap.add_argument("-o", "--out", type=Path, default=Path("trials.csv"))
    ap.add_argument("--warmup", type=float, default=2.0,
                    help="seconds at the start of each trial to ignore (default 2)")
    ap.add_argument("--exclude", nargs="*", default=list(DEFAULT_EXCLUDE),
                    help="sub-folder names to skip (default: %(default)s)")
    a = ap.parse_args(argv)

    def excluded(d):
        rel = d.relative_to(a.raw_dir).parts
        return any(p in a.exclude for p in rel)

    dirs = sorted(d for d in a.raw_dir.rglob("*") if is_trial_dir(d) and not excluded(d))
    if is_trial_dir(a.raw_dir):
        dirs.insert(0, a.raw_dir)
    if not dirs:
        sys.exit(f"no trial folders found under {a.raw_dir}")

    rows = [parse_trial(d, a.warmup) for d in dirs]
    df = pd.DataFrame(rows)

    # RTT inflation: loaded median RTT minus the idle RTT. run_trial.py pings
    # for 5 s before the download starts, so every trial has its own idle RTT;
    # otherwise use the median of the baseline (no-download) trials.
    base = df.loc[df["qdisc"] == "baseline", "rtt_median_ms"].dropna()
    idle = df["rtt_idle_median_ms"] if "rtt_idle_median_ms" in df else pd.Series(math.nan, index=df.index)
    if len(base):
        idle = idle.fillna(base.median())
    if idle.notna().any():
        df["rtt_inflation_ms"] = df["rtt_median_ms"] - idle
    else:
        warn("no idle RTT and no baseline trial; rtt_inflation_ms not computed")

    df = df.sort_values(["qdisc", "limit", "repeat"], na_position="first")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(a.out, index=False, float_format="%.3f")
    print(f"parsed {len(df)} trials -> {a.out}")


if __name__ == "__main__":
    main()
