#!/usr/bin/env bash
# netns_bench.sh - small Linux-namespace copy of our topology (network.py), used
# to TEST the parser and plotting scripts on real logs without Mininet.
#
#   hBulk  ─┐
#           s1 ── r1 ──(10 Mbps HTB + pfifo|codel|fq_codel, limit N)── hDst
#   hProbe ─┘
#
# Each host is a network namespace, s1 is a Linux bridge, links are veth pairs.
# This is the same structure Mininet builds internally.
#
# One trial follows code/run_trial.py and writes the same files:
#   * tc_before.txt, then ping -i 0.2 -D hProbe -> hDst      (ping.txt)
#   * 5 s idle, then 30 s iperf3 -p 5201 -J hBulk -> hDst    (iperf3.json)
#     and short flows with short_flows.py: hDst downloads 100 KB from hProbe
#     every 1 s on a new connection                          (fct.csv)
#   * 5 s idle, stop ping, tc_after.txt
#
# Usage (root, from the repo root):
#   tests/netns_bench.sh <outdir> <fifo|codel|fq_codel|baseline> <limit> <rep> [duration]
# Folder name like run_trial.py: <outdir>/<qdisc>_L<limit>_r<rep>  (baseline_r<rep>)
set -u
OUT=$1; Q=$2; LIMIT=$3; REP=$4; DUR=${5:-30}
RATE=10mbit
CC=cubic
IDLE=5                                   # seconds of ping before / after the load
SF="$(cd "$(dirname "$0")/.." && pwd)/short_flows.py"
NAME="${Q}_L${LIMIT}_r${REP}"; [ "$Q" = baseline ] && NAME="baseline_r${REP}"
D="$OUT/$NAME"; mkdir -p "$D"

NS="hBulk hProbe r1 hDst s1"
cleanup() {
  for n in $NS; do ip netns pids $n 2>/dev/null | xargs -r kill 2>/dev/null; done
  sleep 0.3
  for n in $NS; do ip netns del $n 2>/dev/null; done
}
cleanup
for n in $NS; do ip netns add $n; ip -n $n link set lo up; done
x() { ip netns exec "$@"; }

# s1 = bridge inside namespace s1
x s1 ip link add br0 type bridge; x s1 ip link set br0 up
link_to_s1() {   # host ifname
  ip link add "$2" netns "$1" type veth peer name "s1-$1" netns s1
  x s1 ip link set "s1-$1" master br0; x s1 ip link set "s1-$1" up
  x "$1" ip link set "$2" up
}
link_to_s1 hBulk  eth0
link_to_s1 hProbe eth0
link_to_s1 r1     eth0
ip link add eth0 netns hDst type veth peer name eth1 netns r1
x hDst ip link set eth0 up; x r1 ip link set eth1 up

x hBulk  ip addr add 10.0.1.1/24 dev eth0; x hBulk  ip route add default via 10.0.1.254
x hProbe ip addr add 10.0.1.2/24 dev eth0; x hProbe ip route add default via 10.0.1.254
x r1     ip addr add 10.0.1.254/24 dev eth0
x r1     ip addr add 10.0.2.254/24 dev eth1
x hDst   ip addr add 10.0.2.1/24 dev eth0;  x hDst   ip route add default via 10.0.2.254
x r1 sysctl -qw net.ipv4.ip_forward=1

for n in hBulk hProbe r1 hDst; do
  for i in $(x $n ls /sys/class/net | grep -v lo); do
    x $n ethtool -K $i tso off gso off gro off >/dev/null 2>&1   # real packet sizes in the queue
  done
done

# same TCP congestion control in every host (per-namespace sysctl)
for n in hBulk hProbe hDst; do x $n sysctl -qw net.ipv4.tcp_congestion_control=$CC; done

# Bottleneck: r1 -> hDst, same commands as set_queue() in network.py
# (baseline keeps the same 10 Mbps shaping, just no bulk flow)
x r1 tc qdisc add dev eth1 root handle 1: htb default 10
x r1 tc class add dev eth1 parent 1: classid 1:10 htb rate $RATE ceil $RATE
case "$Q" in fq_codel|codel|pie) LEAF=$Q ;; *) LEAF=pfifo ;; esac
x r1 tc qdisc add dev eth1 parent 1:10 handle 10: $LEAF limit $LIMIT   || { echo "ERROR: kernel has no '$LEAF' qdisc here"; cleanup; rm -rf "$D"; exit 2; }

# servers: short-flow file server on hProbe, iperf3 on hDst
SRV=$(mktemp -d)
x hProbe python3 "$SF" server --size-kb 100 --dir "$SRV" >/dev/null 2>&1 &
x hDst iperf3 -s -p 5201 -D >/dev/null 2>&1
for k in $(seq 50); do x hDst curl -s -o /dev/null -m 1 http://10.0.1.2:8000/ && break; sleep 0.2; done
x hProbe ping -c 3 -W 1 10.0.2.1 >/dev/null || { echo "topology broken"; cleanup; exit 1; }

x r1 tc -s qdisc show dev eth1 > "$D/tc_before.txt"
echo "{\"qdisc\": \"$Q\", \"limit\": $LIMIT, \"repeat\": $REP, \"loaded\": $([ $Q = baseline ] && echo false || echo true), \"rate\": \"$RATE\", \"cc\": \"$CC\", \"duration_s\": $DUR, \"env\": \"netns_bench\"}" > "$D/meta.json"

x hProbe ping -i 0.2 -D 10.0.2.1 > "$D/ping.txt" 2>&1 &
PING=$!
sleep $IDLE
x hDst python3 "$SF" client --server 10.0.1.2 --duration $DUR --interval 1   --out "$D/fct.csv" >/dev/null 2>&1 &
FCT=$!
if [ "$Q" != baseline ]; then
  x hBulk iperf3 -c 10.0.2.1 -p 5201 -t $DUR -J > "$D/iperf3.json" 2>&1
else
  sleep $DUR
fi
wait $FCT
sleep $IDLE
kill -INT $PING; wait $PING                # SIGINT: ping prints its summary line
x r1 tc -s qdisc show dev eth1 > "$D/tc_after.txt"
rm -rf "$SRV"
cleanup
echo "done $NAME"
