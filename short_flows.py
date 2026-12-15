#!/usr/bin/env python3
"""
Short flows for measuring flow completion time (FCT) - v2: several sizes, either direction.

    server  serves one file per size (default 10, 100, 1000, 10000 KB) over HTTP.
    client  downloads them in turn (10 KB, 100 KB, 1 MB, 10 MB, 10 KB, ...),
            one every --interval seconds for --duration seconds, each on a NEW TCP
            connection, and logs how long each download took.

Direction = where the server runs (data flows server -> client):
    download: server on hProbe (10.0.3.1), client on hDst   -> data crosses r1 -> r2
    upload:   server on hDst   (10.0.2.1), client on hProbe -> data crosses r2 -> r1

FCT = time from opening the connection until the last byte arrives
(TCP handshake + HTTP request + transfer), in milliseconds.

Quick test inside the Mininet CLI (started with network.py):
    hProbe python3 short_flows.py server &
    hDst python3 short_flows.py client --server 10.0.3.1 --duration 30 --out fct_test.csv

Other scripts can call start_server(host) and run_client(host, server_ip, out).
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
SIZES_KB = [10, 100, 1000, 10000]
SCRIPT = os.path.abspath(__file__)


def file_name(size_kb):
    return f"flow_{size_kb}k.bin"


# ---------- server ----------

class QuietHandler(SimpleHTTPRequestHandler):
    """Serve files without printing a log line for every request."""

    def log_message(self, *args):
        pass


def serve(directory, sizes_kb, port):
    os.makedirs(directory, exist_ok=True)
    for size in sizes_kb:
        with open(os.path.join(directory, file_name(size)), "wb") as f:
            f.write(os.urandom(size * 1024))   # random bytes: nothing can compress them
    handler = partial(QuietHandler, directory=directory)
    ThreadingHTTPServer(("0.0.0.0", port), handler).serve_forever()


# ---------- client ----------

# No proxy, even if the VM has one set: we want a direct connection.
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def one_flow(url, timeout):
    """Download a file once on a new connection. Returns (fct_ms, bytes, error)."""
    start = time.perf_counter()
    try:
        with OPENER.open(url, timeout=timeout) as resp:
            nbytes = len(resp.read())
        return (time.perf_counter() - start) * 1000, nbytes, ""
    except Exception as e:  # timeout, connection refused, ...
        return (time.perf_counter() - start) * 1000, 0, type(e).__name__


def client(server, port, sizes_kb, duration, interval, timeout, out):
    rows = []
    t0 = time.time()
    next_start = t0
    i = 0
    while next_start - t0 < duration:
        wait = next_start - time.time()
        if wait > 0:
            time.sleep(wait)
        size = sizes_kb[i % len(sizes_kb)]
        i += 1
        start_s = time.time() - t0
        fct_ms, nbytes, error = one_flow(f"http://{server}:{port}/{file_name(size)}", timeout)
        if not error and nbytes != size * 1024:
            error = "ShortRead"
        rows.append({"start_s": round(start_s, 3), "size_kb": size, "fct_ms": round(fct_ms, 3),
                     "bytes": nbytes, "error": error})
        # Flows run one after another. If a flow takes longer than the
        # interval, the next one starts right after it ends.
        next_start = max(next_start + interval, time.time())

    with open(out, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["start_s", "size_kb", "fct_ms", "bytes", "error"])
        writer.writeheader()
        writer.writerows(rows)

    for size in sizes_kb:
        mine = [r for r in rows if r["size_kb"] == size]
        ok = sorted(r["fct_ms"] for r in mine if not r["error"])
        failed = len(mine) - len(ok)
        if ok:
            p95 = statistics.quantiles(ok, n=20)[18] if len(ok) >= 2 else ok[0]
            print(f"{size:>6} KB  flows: {len(mine):3d}  failed: {failed}  "
                  f"median FCT: {statistics.median(ok):9.1f} ms  p95: {p95:9.1f} ms")
        else:
            print(f"{size:>6} KB  flows: {len(mine):3d}  failed: {failed}  (no successful flows)")
    print(f"saved to {out}")


# ---------- helpers for other scripts (Mininet hosts) ----------

def start_server(host, sizes_kb=SIZES_KB, directory=None, port=PORT):
    """Start the file server in the background on a Mininet host."""
    directory = directory or f"/tmp/fct_server_{host.name}"
    proc = host.popen(["python3", SCRIPT, "server", "--sizes",
                       ",".join(map(str, sizes_kb)), "--dir", directory, "--port", str(port)])
    time.sleep(1)  # give it a moment to start listening
    return proc


def run_client(host, server_ip, out, sizes_kb=SIZES_KB, duration=30, interval=1.0,
               timeout=60, port=PORT):
    """Run the short flows on a Mininet host. Blocks until done."""
    return host.cmd(f"python3 {SCRIPT} client --server {server_ip} --port {port} "
                    f"--sizes {','.join(map(str, sizes_kb))} --duration {duration} "
                    f"--interval {interval} --timeout {timeout} --out {out}")


def main():
    parser = argparse.ArgumentParser(description="Short flows for FCT")
    sub = parser.add_subparsers(dest="mode", required=True)
    sizes_help = "comma-separated sizes in KB, e.g. 10,100,1000,10000"

    s = sub.add_parser("server", help="run on the sending host")
    s.add_argument("--sizes", default=",".join(map(str, SIZES_KB)), help=sizes_help)
    s.add_argument("--dir", default="/tmp/fct_server")
    s.add_argument("--port", type=int, default=PORT)

    c = sub.add_parser("client", help="run on the receiving host")
    c.add_argument("--server", default="10.0.3.1", help="server IP (default: hProbe)")
    c.add_argument("--port", type=int, default=PORT)
    c.add_argument("--sizes", default=",".join(map(str, SIZES_KB)), help=sizes_help)
    c.add_argument("--duration", type=float, default=30, help="seconds")
    c.add_argument("--interval", type=float, default=1.0, help="seconds between flow starts")
    c.add_argument("--timeout", type=float, default=60, help="give up on one flow after this")
    c.add_argument("--out", default="fct.csv")

    args = parser.parse_args()
    sizes = [int(x) for x in args.sizes.split(",") if x.strip()]
    if args.mode == "server":
        serve(args.dir, sizes, args.port)
    else:
        client(args.server, args.port, sizes, args.duration, args.interval, args.timeout, args.out)


if __name__ == "__main__":
    main()
