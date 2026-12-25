#!/usr/bin/env python3
"""
Bufferbloat testbed (Group 10) - v2, dumbbell topology (after the 8.12 check-in).

            "server side"                                    "home side"
    hBulk  (10.0.1.1) --+                               +-- hDst  (10.0.2.1)  real-time receiver
    hProbe (10.0.3.1) --r1 ==(10 Mbps, BOTH directions)== r2-- hSink (10.0.4.1)  2nd bulk receiver
    hLocal (10.0.5.1) --+
                   r1-eth1                         r2-eth0
                  ("down")                          ("up")

- No switches: every host is connected straight to a router (lecturer's request).
- The r1 <-> r2 link is the bottleneck in both directions:
    download = r1 -> r2, queue on r1-eth1
    upload   = r2 -> r1, queue on r2-eth0
  The same queue type and limit are set on both.
- hLocal is on the server side, so bulk traffic hBulk -> hLocal does NOT cross the
  bottleneck (control case for "bulk to another destination").
- Ping hProbe <-> hDst now crosses the bottleneck both ways.

Run (Mininet CLI):
    sudo python3 network.py --qdisc fifo --limit 500
    sudo python3 network.py --qdisc fq_codel --limit 500     (also: codel, pie)

Use from other scripts:
    from network import build_net, disable_offloads, set_bottleneck, start_monitors, stop_monitors, IP
"""
import argparse
import os
import re
import sys
import time

RATE = "10mbit"                     # bottleneck speed, each direction
RATE_BPS = 10e6
DOWN_DEV = "r1-eth1"                # r1 -> r2 (download direction)
UP_DEV = "r2-eth0"                  # r2 -> r1 (upload direction)
BOTTLENECK = DOWN_DEV               # kept so older scripts still find the download queue
QDISCS = ["fifo", "codel", "fq_codel", "pie"]
SCRIPT = os.path.abspath(__file__)

IP = {
    "hBulk": "10.0.1.1",
    "hProbe": "10.0.3.1",
    "hLocal": "10.0.5.1",
    "hDst": "10.0.2.1",
    "hSink": "10.0.4.1",
}


# ---------------------------------------------------------------- topology --

def build_net():
    """Create the dumbbell network (not started yet)."""
    from mininet.link import Link
    from mininet.net import Mininet
    from mininet.node import Node

    class Router(Node):
        """A normal Mininet host that forwards packets between its interfaces."""

        def config(self, **params):
            super().config(**params)
            self.cmd("sysctl -w net.ipv4.ip_forward=1")

        def terminate(self):
            self.cmd("sysctl -w net.ipv4.ip_forward=0")
            super().terminate()

    # Plain Link (not TCLink): Mininet adds no shaping of its own,
    # so the only queues we control are the ones set by set_bottleneck().
    net = Mininet(controller=None, link=Link, autoSetMacs=True)

    # Each router sends everything it isn't directly connected to across the bottleneck.
    r1 = net.addHost("r1", cls=Router, ip=None, defaultRoute="via 10.0.9.2")
    r2 = net.addHost("r2", cls=Router, ip=None, defaultRoute="via 10.0.9.1")
    hBulk = net.addHost("hBulk", ip="10.0.1.1/24", defaultRoute="via 10.0.1.254")
    hProbe = net.addHost("hProbe", ip="10.0.3.1/24", defaultRoute="via 10.0.3.254")
    hLocal = net.addHost("hLocal", ip="10.0.5.1/24", defaultRoute="via 10.0.5.254")
    hDst = net.addHost("hDst", ip="10.0.2.1/24", defaultRoute="via 10.0.2.254")
    hSink = net.addHost("hSink", ip="10.0.4.1/24", defaultRoute="via 10.0.4.254")

    # The bottleneck link between the two routers (a tiny /30 subnet).
    net.addLink(r1, r2, intfName1="r1-eth1", params1={"ip": "10.0.9.1/30"},
                intfName2="r2-eth0", params2={"ip": "10.0.9.2/30"})
    # Server side: each host straight to r1.
    net.addLink(hBulk, r1, intfName2="r1-eth0", params2={"ip": "10.0.1.254/24"})
    net.addLink(hProbe, r1, intfName2="r1-eth2", params2={"ip": "10.0.3.254/24"})
    net.addLink(hLocal, r1, intfName2="r1-eth3", params2={"ip": "10.0.5.254/24"})
    # Home side: each host straight to r2.
    net.addLink(hDst, r2, intfName2="r2-eth1", params2={"ip": "10.0.2.254/24"})
    net.addLink(hSink, r2, intfName2="r2-eth2", params2={"ip": "10.0.4.254/24"})
    return net


def disable_offloads(net):
    """Turn off TSO/GSO/GRO so each queue entry is one real packet (max 1500 B).
    Without this, Linux merges packets into 64 KB 'super-packets' and a queue
    limit of 100 packets would mean far more data than it should."""
    for host in net.hosts:
        for intf in host.intfList():
            if intf.name != "lo":
                host.cmd(f"ethtool -K {intf.name} tso off gso off gro off")


# ------------------------------------------------------------------ queues --

def leaf_qdisc(qdisc, limit):
    if qdisc == "fifo":
        return f"pfifo limit {limit}"            # plain drop-tail queue
    if qdisc == "codel":
        return f"codel limit {limit}"            # one queue, drops when packets wait too long
    if qdisc == "fq_codel":
        return f"fq_codel limit {limit}"         # one queue per flow + CoDel on each
    if qdisc == "pie":
        return f"pie limit {limit}"              # another AQM, for comparison
    raise ValueError(f"unknown qdisc: {qdisc} (choose from {QDISCS})")


def set_queue(router, qdisc, limit, dev=None, rate_mbit=10):
    """Bottleneck on one interface: HTB limits the speed (default 10 Mbps), and the
    leaf qdisc under it is the queue being tested. Returns 'tc -s qdisc' output."""
    if dev is None:
        dev = DOWN_DEV if router.name == "r1" else UP_DEV
    router.cmd(f"tc qdisc del dev {dev} root 2>/dev/null")
    router.cmd(f"tc qdisc add dev {dev} root handle 1: htb default 10")
    router.cmd(f"tc class add dev {dev} parent 1: classid 1:10 htb rate {rate_mbit}mbit ceil {rate_mbit}mbit")
    router.cmd(f"tc qdisc add dev {dev} parent 1:10 handle 10: {leaf_qdisc(qdisc, limit)}")
    return router.cmd(f"tc -s qdisc show dev {dev}")


def set_bottleneck(net, qdisc, limit, rate_mbit=10):
    """Same queue type and limit on BOTH directions of the r1 <-> r2 link.
    Returns the 'tc -s qdisc' output of both, for logging."""
    down = set_queue(net["r1"], qdisc, limit, DOWN_DEV, rate_mbit)
    up = set_queue(net["r2"], qdisc, limit, UP_DEV, rate_mbit)
    return f"### down ({DOWN_DEV})\n{down}\n### up ({UP_DEV})\n{up}"


def qdisc_stats(net):
    """'tc -s qdisc' of both bottleneck directions, e.g. for tc_before/tc_after."""
    return (f"### down ({DOWN_DEV})\n" + net["r1"].cmd(f"tc -s qdisc show dev {DOWN_DEV}") +
            f"\n### up ({UP_DEV})\n" + net["r2"].cmd(f"tc -s qdisc show dev {UP_DEV}"))


# ----------------------------------------------------------- queue monitor --

LEAF_BLOCK = re.compile(r"^qdisc (\S+) 10: .*?(?=^qdisc |\Z)", re.S | re.M)
SENT = re.compile(r"Sent (\d+) bytes (\d+) pkt \(dropped (\d+), overlimits (\d+)")
BACKLOG = re.compile(r"backlog (\d+(?:\.\d+)?)([KM]?)b (\d+)p")


def parse_leaf(tc_output, rate_bps=RATE_BPS):
    """Numbers of the tested queue (handle 10:) from 'tc -s qdisc show dev X'."""
    m = LEAF_BLOCK.search(tc_output)
    if not m:
        return None
    block = m.group(0)
    s, b = SENT.search(block), BACKLOG.search(block)
    if not s or not b:
        return None
    scale = {"": 1, "K": 1000, "M": 1000000}[b.group(2)]
    backlog_bytes = int(float(b.group(1)) * scale)
    return {
        "sent_bytes": int(s.group(1)), "sent_pkts": int(s.group(2)),
        "drops": int(s.group(3)),
        "backlog_bytes": backlog_bytes, "backlog_pkts": int(b.group(3)),
        # estimated queueing delay: how long the backlog takes to send at the link rate
        "sojourn_est_ms": round(backlog_bytes * 8 / rate_bps * 1000, 3),
    }


def monitor(dev, out, interval, flows_out=None, flows_every=1.0, rate_mbit=10):
    """Runs INSIDE a router: sample the queue every `interval` s into a CSV.
    With flows_out, also dump fq_codel's per-flow stats every `flows_every` s."""
    import subprocess
    cols = ["time_s", "backlog_bytes", "backlog_pkts", "drops", "sent_pkts", "sojourn_est_ms"]
    t0 = time.time()
    next_flows = t0
    flows_file = open(flows_out, "w") if flows_out else None
    with open(out, "w") as f:
        f.write(",".join(cols) + "\n")
        while True:
            now = time.time()
            txt = subprocess.run(["tc", "-s", "qdisc", "show", "dev", dev],
                                 capture_output=True, text=True).stdout
            row = parse_leaf(txt, rate_mbit * 1e6)
            if row:
                row["time_s"] = round(now - t0, 3)
                f.write(",".join(str(row[c]) for c in cols) + "\n")
                f.flush()
            if flows_file and now >= next_flows:
                cls = subprocess.run(["tc", "-s", "class", "show", "dev", dev, "parent", "10:"],
                                     capture_output=True, text=True).stdout
                flows_file.write(f"### t={now - t0:.3f}\n{cls}\n")
                flows_file.flush()
                next_flows += flows_every
            time.sleep(max(0.0, interval - (time.time() - now)))


def start_monitors(net, outdir, interval=0.1, per_flow=True, rate_mbit=10):
    """Start one queue monitor per bottleneck direction. Writes
    outdir/queue_down.csv, outdir/queue_up.csv (and *_flows.txt for fq_codel)."""
    procs = []
    for router, dev, name in (("r1", DOWN_DEV, "down"), ("r2", UP_DEV, "up")):
        cmd = ["python3", SCRIPT, "monitor", "--dev", dev, "--interval", str(interval),
               "--out", os.path.join(outdir, f"queue_{name}.csv"), "--rate", str(rate_mbit)]
        if per_flow:
            cmd += ["--flows-out", os.path.join(outdir, f"queue_{name}_flows.txt")]
        procs.append(net[router].popen(cmd))
    return procs


def stop_monitors(procs):
    for p in procs:
        p.terminate()
    for p in procs:
        p.wait()


# -------------------------------------------------------------------- main --

def start(qdisc, limit, rate_mbit=10):
    """Build, start and configure the network. Returns the started net."""
    net = build_net()
    net.start()
    disable_offloads(net)
    print(set_bottleneck(net, qdisc, limit, rate_mbit))
    return net


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "monitor":
        p = argparse.ArgumentParser()
        p.add_argument("mode")
        p.add_argument("--dev", required=True)
        p.add_argument("--out", required=True)
        p.add_argument("--interval", type=float, default=0.1)
        p.add_argument("--flows-out")
        p.add_argument("--rate", type=float, default=10, help="link rate in Mbps")
        a = p.parse_args()
        monitor(a.dev, a.out, a.interval, a.flows_out, rate_mbit=a.rate)
        return

    parser = argparse.ArgumentParser(description="Bufferbloat testbed (dumbbell)")
    parser.add_argument("--qdisc", choices=QDISCS, default="fifo")
    parser.add_argument("--limit", type=int, default=100, help="queue limit in packets")
    parser.add_argument("--rate", type=float, default=10, help="bottleneck speed in Mbps")
    args = parser.parse_args()

    from mininet.cli import CLI
    from mininet.log import setLogLevel
    setLogLevel("info")
    net = start(args.qdisc, args.limit, args.rate)
    net.pingAll()
    CLI(net)
    net.stop()


if __name__ == "__main__":
    main()
