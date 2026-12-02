#!/usr/bin/env python3
"""Unit tests for code/analysis/parse_trials.py on small hand-made logs.

Run:  python3 -m pytest tests/      (or just: python3 tests/test_parser.py)
The log snippets below copy the exact output format of Linux ping, iperf3 -J
and `tc -s qdisc`; the numbers are made up so the expected results are easy
to check by hand.
"""
import json
import math
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "code" / "analysis"))
import parse_trials as pt  # noqa: E402

PING = """PING 10.0.2.1 (10.0.2.1) 56(84) bytes of data.
64 bytes from 10.0.2.1: icmp_seq=1 ttl=63 time=1.00 ms
64 bytes from 10.0.2.1: icmp_seq=2 ttl=63 time=2.00 ms
64 bytes from 10.0.2.1: icmp_seq=3 ttl=63 time=10.0 ms
64 bytes from 10.0.2.1: icmp_seq=4 ttl=63 time=20.0 ms
64 bytes from 10.0.2.1: icmp_seq=6 ttl=63 time=30.0 ms
64 bytes from 10.0.2.1: icmp_seq=7 ttl=63 time=40.0 ms

--- 10.0.2.1 ping statistics ---
8 packets transmitted, 6 received, 25% packet loss, time 1400ms
"""

TC_FQ_BEFORE = """qdisc htb 1: root refcnt 2 r2q 10 default 0x10 direct_packets_stat 0 direct_qlen 1000
 Sent 0 bytes 0 pkt (dropped 0, overlimits 0 requeues 0)
 backlog 0b 0p requeues 0
qdisc fq_codel 10: parent 1:10 limit 50p flows 1024 quantum 1514 target 5ms interval 100ms memory_limit 32Mb ecn drop_batch 64
 Sent 1000 bytes 10 pkt (dropped 0, overlimits 0 requeues 0)
 backlog 0b 0p requeues 0
  maxpacket 0 drop_overlimit 0 new_flow_count 0 ecn_mark 0
  new_flows_len 0 old_flows_len 0
"""
TC_FQ_AFTER = """qdisc htb 1: root refcnt 2 r2q 10 default 0x10 direct_packets_stat 0 direct_qlen 1000
 Sent 37000000 bytes 25000 pkt (dropped 120, overlimits 30000 requeues 0)
 backlog 0b 0p requeues 0
qdisc fq_codel 10: parent 1:10 limit 50p flows 1024 quantum 1514 target 5ms interval 100ms memory_limit 32Mb ecn drop_batch 64
 Sent 37001000 bytes 24890 pkt (dropped 110, overlimits 0 requeues 0)
 backlog 3028b 2p requeues 0
  maxpacket 1514 drop_overlimit 40 new_flow_count 300 ecn_mark 0
  new_flows_len 0 old_flows_len 1
"""


def iperf_json(mbps=9.5, retr=42, n=5):
    return json.dumps({
        "intervals": [{"sum": {"start": i, "end": i + 1, "bits_per_second": (5e6 if i == 0 else 10e6)}}
                      for i in range(n)],
        "end": {"sum_sent": {"bits_per_second": 9.6e6, "retransmits": retr},
                "sum_received": {"bits_per_second": mbps * 1e6, "seconds": n}}})


def make_trial(root, name, files):
    d = Path(root) / name
    d.mkdir(parents=True)
    for fn, txt in files.items():
        (d / fn).write_text(txt)
    return d


def test_ping_basic_and_warmup():
    with tempfile.TemporaryDirectory() as t:
        p = Path(t) / "ping.txt"
        p.write_text(PING)
        r = pt.parse_ping(p)
        assert r["rtt_n"] == 6
        assert r["rtt_median_ms"] == 15.0                 # median of 1,2,10,20,30,40
        assert r["ping_loss_pct"] == 25.0                 # from the summary line
        assert r["rtt_min_ms"] == 1.0 and r["rtt_max_ms"] == 40.0
        r = pt.parse_ping(p, warmup_s=0.4)               # drops seq 1,2 (t=0, 0.2)
        assert r["rtt_n"] == 4 and r["rtt_median_ms"] == 25.0


def test_fct_formats():
    with tempfile.TemporaryDirectory() as t:
        a = Path(t) / "a.csv"
        a.write_text("start_s,fct_s,status\n0,0.100,ok\n1,0.300,ok\n2,0.025,fail\n3,0.200,ok\n")
        r = pt.parse_fct(a)
        assert r["fct_n"] == 3 and r["fct_failed"] == 1
        assert math.isclose(r["fct_median_ms"], 200.0)
        b = Path(t) / "b.txt"                                # curl -w '%{time_total}\n'
        b.write_text("0.050\n0.150\nTIMEOUT\n0.250\n")
        r = pt.parse_fct(b)
        assert r["fct_n"] == 3 and r["fct_failed"] == 1
        assert math.isclose(r["fct_median_ms"], 150.0)
        c = Path(t) / "c.csv"
        c.write_text("flow,fct_ms\n1,80\n2,120\n")
        assert math.isclose(pt.parse_fct(c)["fct_median_ms"], 100.0)


def test_iperf3():
    with tempfile.TemporaryDirectory() as t:
        p = Path(t) / "iperf3.json"
        p.write_text(iperf_json())
        r = pt.parse_iperf3(p, warmup_s=1)
        assert math.isclose(r["goodput_mbps"], 9.5)
        assert math.isclose(r["goodput_steady_mbps"], 10.0)   # first interval skipped
        assert r["tcp_retransmits"] == 42


def test_tc_fq_codel_delta():
    with tempfile.TemporaryDirectory() as t:
        b, a = Path(t) / "b.txt", Path(t) / "a.txt"
        b.write_text(TC_FQ_BEFORE)
        a.write_text(TC_FQ_AFTER)
        r = pt.parse_tc(b, a, "fq_codel")
        assert r["qdisc_dropped"] == 110
        assert r["qdisc_sent_pkts"] == 24880
        assert r["qdisc_backlog_end_pkts"] == 2
        assert r["fqc_drop_overlimit"] == 40


def test_end_to_end_csv():
    with tempfile.TemporaryDirectory() as t:
        make_trial(t, "fq_codel_limit50_rep1", {"ping.txt": PING, "iperf3.json": iperf_json(),
                                                "tc_before.txt": TC_FQ_BEFORE, "tc_after.txt": TC_FQ_AFTER,
                                                "fct.csv": "start_s,fct_s,status\n0,0.1,ok\n"})
        make_trial(t, "baseline_rep1", {"ping.txt": PING.replace("time=40.0", "time=1.00"),
                                        "meta.json": json.dumps({"qdisc": "baseline", "loaded": False})})
        out = Path(t) / "trials.csv"
        pt.main([t, "-o", str(out), "--warmup", "0"])
        import pandas as pd
        df = pd.read_csv(out)
        assert len(df) == 2
        fq = df[df.qdisc == "fq_codel"].iloc[0]
        assert fq["limit"] == 50 and fq["repeat"] == 1, fq.to_dict()
        assert "rtt_inflation_ms" in df.columns


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
