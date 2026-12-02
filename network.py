#!/usr/bin/env python3
"""
Bufferbloat testbed (Group 10).

Topology:
    hBulk  (10.0.1.1) --+
                        s1 ---- r1 ====(10 Mbps bottleneck)==== hDst (10.0.2.1)
    hProbe (10.0.1.2) --+

- hBulk sends the big TCP download (iperf3).
- hProbe sends the latency-sensitive traffic (ping, short flows).
- r1 is a Linux router. Its output interface towards hDst (r1-eth1) is the
  bottleneck, and the queue we test (FIFO or FQ-CoDel) sits on it.

Run:
    sudo python3 network.py --qdisc fifo --limit 100
    sudo python3 network.py --qdisc fq_codel --limit 100
Other scripts can import build_net(), disable_offloads() and set_queue().
"""
import argparse

from mininet.cli import CLI
from mininet.link import Link
from mininet.log import info, setLogLevel
from mininet.net import Mininet
from mininet.node import Node, OVSBridge

RATE = "10mbit"           # bottleneck speed
BOTTLENECK = "r1-eth1"    # r1's interface towards hDst


class Router(Node):
    """A normal Mininet host that forwards packets between its interfaces."""

    def config(self, **params):
        super().config(**params)
        self.cmd("sysctl -w net.ipv4.ip_forward=1")

    def terminate(self):
        self.cmd("sysctl -w net.ipv4.ip_forward=0")
        super().terminate()


def build_net():
    """Create the 5-node network (not started yet)."""
    # Plain Link (not TCLink): Mininet adds no shaping of its own,
    # so the only queue we control is the one we set on r1.
    net = Mininet(switch=OVSBridge, controller=None, link=Link, autoSetMacs=True)

    # Left subnet 10.0.1.0/24 (senders), right subnet 10.0.2.0/24 (receiver).
    r1 = net.addHost("r1", cls=Router, ip="10.0.1.254/24")
    hBulk = net.addHost("hBulk", ip="10.0.1.1/24", defaultRoute="via 10.0.1.254")
    hProbe = net.addHost("hProbe", ip="10.0.1.2/24", defaultRoute="via 10.0.1.254")
    hDst = net.addHost("hDst", ip="10.0.2.1/24", defaultRoute="via 10.0.2.254")
    s1 = net.addSwitch("s1")

    net.addLink(hBulk, s1)
    net.addLink(hProbe, s1)
    net.addLink(s1, r1, intfName2="r1-eth0", params2={"ip": "10.0.1.254/24"})
    net.addLink(r1, hDst, intfName1="r1-eth1", params1={"ip": "10.0.2.254/24"})
    return net


def disable_offloads(net):
    """Turn off TSO/GSO/GRO so each queue entry is one real packet (max 1500 B).
    Without this, Linux merges packets into 64 KB 'super-packets' and a queue
    limit of 100 packets would mean far more data than it should."""
    for host in net.hosts:
        for intf in host.intfList():
            if intf.name != "lo":
                host.cmd(f"ethtool -K {intf.name} tso off gso off gro off")


def set_queue(r1, qdisc, limit):
    """Put the bottleneck on r1-eth1: HTB limits the speed to 10 Mbps,
    and the leaf qdisc (pfifo or fq_codel) is the queue being tested.
    Returns the output of 'tc -s qdisc' so it can be checked or logged."""
    dev = BOTTLENECK
    r1.cmd(f"tc qdisc del dev {dev} root 2>/dev/null")
    r1.cmd(f"tc qdisc add dev {dev} root handle 1: htb default 10")
    r1.cmd(f"tc class add dev {dev} parent 1: classid 1:10 htb rate {RATE} ceil {RATE}")
    if qdisc == "fifo":
        leaf = f"pfifo limit {limit}"          # plain drop-tail queue
    elif qdisc == "fq_codel":
        leaf = f"fq_codel limit {limit}"       # per-flow queues + CoDel
    else:
        raise ValueError(f"unknown qdisc: {qdisc}")
    r1.cmd(f"tc qdisc add dev {dev} parent 1:10 handle 10: {leaf}")
    return r1.cmd(f"tc -s qdisc show dev {dev}")


def main():
    parser = argparse.ArgumentParser(description="Bufferbloat testbed")
    parser.add_argument("--qdisc", choices=["fifo", "fq_codel"], default="fifo")
    parser.add_argument("--limit", type=int, default=100, help="queue limit in packets")
    args = parser.parse_args()

    setLogLevel("info")
    net = build_net()
    net.start()
    disable_offloads(net)
    info(f"*** Queue on {BOTTLENECK}: {args.qdisc}, limit {args.limit}\n")
    info(set_queue(net["r1"], args.qdisc, args.limit))
    net.pingAll()
    CLI(net)
    net.stop()


if __name__ == "__main__":
    main()
