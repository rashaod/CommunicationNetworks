#!/usr/bin/env python3
"""
Short flows for measuring flow completion time (FCT).

    server  (run on hProbe): serves one file of --size-kb KB over HTTP.
    client  (run on hDst):   downloads that file every --interval seconds for
                             --duration seconds, opening a NEW TCP connection
                             each time, and logs how long each download took.

The data goes hProbe -> s1 -> r1 -> hDst, so it crosses the same bottleneck
queue (r1-eth1) as the bulk iperf3 download from hBulk.

FCT = time from opening the connection until the last byte arrives
(TCP handshake + HTTP request + transfer), in milliseconds.

Quick test inside the Mininet CLI (started with network.py):
    hProbe python3 short_flows.py server &
    hDst iperf3 -s -D
    hBulk iperf3 -c 10.0.2.1 -t 30 &
    hDst python3 short_flows.py client --server 10.0.1.2 --duration 25 --out fct_test.csv

Other scripts can call start_server(host) and run_client(host, ...).
"""
import argparse
import csv
import os
import statistics
import time
import urllib.request
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

PORT = 8000
FILE_NAME = "flow.bin"
SCRIPT = os.path.abspath(__file__)


# ---------- server (hProbe) ----------

class QuietHandler(SimpleHTTPRequestHandler):
    """Serve files without printing a log line for every request."""

    def log_message(self, *args):
        pass


def serve(directory, size_kb, port):
    os.makedirs(directory, exist_ok=True)
    with open(os.path.join(directory, FILE_NAME), "wb") as f:
        f.write(os.urandom(size_kb * 1024))   # random bytes: nothing can compress them
    handler = partial(QuietHandler, directory=directory)
    ThreadingHTTPServer(("0.0.0.0", port), handler).serve_forever()


# ---------- client (hDst) ----------

# No proxy, even if the VM has one set: we want a direct connection.
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def one_flow(url, timeout):
    """Download the file once on a new connection. Returns (fct_ms, bytes, error)."""
    start = time.perf_counter()
    try:
        with OPENER.open(url, timeout=timeout) as resp:
            nbytes = len(resp.read())
        return (time.perf_counter() - start) * 1000, nbytes, ""
    except Exception as e:  # timeout, connection refused, ...
        return (time.perf_counter() - start) * 1000, 0, type(e).__name__


def client(server, port, duration, interval, timeout, out):
    url = f"http://{server}:{port}/{FILE_NAME}"
    rows = []
    t0 = time.time()
    next_start = t0
    while next_start - t0 < duration:
        wait = next_start - time.time()
        if wait > 0:
            time.sleep(wait)
        start_s = time.time() - t0
        fct_ms, nbytes, error = one_flow(url, timeout)
        rows.append({"start_s": round(start_s, 3), "fct_ms": round(fct_ms, 3),
                     "bytes": nbytes, "error": error})
        # Flows run one after another. If a flow takes longer than the
        # interval, the next one starts right after it ends.
        next_start = max(next_start + interval, time.time())

    with open(out, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["start_s", "fct_ms", "bytes", "error"])
        writer.writeheader()
        writer.writerows(rows)

    ok = sorted(r["fct_ms"] for r in rows if not r["error"])
    failed = len(rows) - len(ok)
    if ok:
        p95 = statistics.quantiles(ok, n=20)[18] if len(ok) >= 2 else ok[0]
        print(f"flows: {len(rows)}  failed: {failed}  "
              f"median FCT: {statistics.median(ok):.1f} ms  p95 FCT: {p95:.1f} ms")
    else:
        print(f"flows: {len(rows)}  failed: {failed}  (no successful flows)")
    print(f"saved to {out}")


# ---------- helpers for other scripts (Mininet hosts) ----------

def start_server(host, size_kb=100, directory="/tmp/fct_server", port=PORT):
    """Start the file server in the background on a Mininet host (e.g. hProbe)."""
    proc = host.popen(["python3", SCRIPT, "server", "--size-kb", str(size_kb),
                       "--dir", directory, "--port", str(port)])
    time.sleep(1)  # give it a moment to start listening
    return proc


def run_client(host, server_ip, out, duration=30, interval=1.0, timeout=10, port=PORT):
    """Run the short flows on a Mininet host (e.g. hDst). Blocks until done."""
    return host.cmd(f"python3 {SCRIPT} client --server {server_ip} --port {port} "
                    f"--duration {duration} --interval {interval} "
                    f"--timeout {timeout} --out {out}")


def main():
    parser = argparse.ArgumentParser(description="Short flows for FCT")
    sub = parser.add_subparsers(dest="mode", required=True)

    s = sub.add_parser("server", help="run on hProbe")
    s.add_argument("--size-kb", type=int, default=100)
    s.add_argument("--dir", default="/tmp/fct_server")
    s.add_argument("--port", type=int, default=PORT)

    c = sub.add_parser("client", help="run on hDst")
    c.add_argument("--server", default="10.0.1.2", help="hProbe's IP")
    c.add_argument("--port", type=int, default=PORT)
    c.add_argument("--duration", type=float, default=30, help="seconds")
    c.add_argument("--interval", type=float, default=1.0, help="seconds between flow starts")
    c.add_argument("--timeout", type=float, default=10, help="give up on one flow after this")
    c.add_argument("--out", default="fct.csv")

    args = parser.parse_args()
    if args.mode == "server":
        serve(args.dir, args.size_kb, args.port)
    else:
        client(args.server, args.port, args.duration, args.interval, args.timeout, args.out)


if __name__ == "__main__":
    main()
