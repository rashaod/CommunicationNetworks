import argparse, os, sys, time
sys.path.insert(0, ".")
from network import (build_net, disable_offloads, set_bottleneck,
                     qdisc_stats, start_monitors, stop_monitors, IP)
from short_flows import start_server, run_client

p = argparse.ArgumentParser()
p.add_argument("--qdisc", choices=["fifo", "codel", "fq_codel", "pie"], default="fifo")
p.add_argument("--limit", type=int, default=100)
p.add_argument("--direction", choices=["down", "up", "both", "none"], default="down")
p.add_argument("--bulk-size", default="cont")   # cont = 30 s, or 1M / 10M / 100M
p.add_argument("--dest", choices=["hDst", "hSink", "hLocal"], default="hDst")
p.add_argument("--run", type=int, default=1)
args = p.parse_args()

out = (f"data/{args.qdisc}_L{args.limit}_{args.direction}_"
       f"{args.bulk_size}_{args.dest}_r{args.run}")
os.makedirs(out, exist_ok=True)
print("Saving to", out)

def save(name, text):
    with open(f"{out}/{name}", "w") as f:
        f.write(text)

net = build_net()
net.start()
try:
    disable_offloads(net)
    save("tc_before.txt", set_bottleneck(net, args.qdisc, args.limit))
    hBulk, hProbe, hDst = net["hBulk"], net["hProbe"], net["hDst"]
    dest = net[args.dest]

    dest.cmd("iperf3 -s -p 5201 -D")
    srv = start_server(hProbe)
    mons = start_monitors(net, out)
    time.sleep(3)

    ping_file = open(f"{out}/ping.txt", "w")
    ping = hProbe.popen(f"ping -i 0.2 -D {IP['hDst']}", stdout=ping_file)
    time.sleep(5)

    bulk = None
    if args.direction != "none":
        size = " -t 30" if args.bulk_size == "cont" else f" -n {args.bulk_size}"
        iperf_file = open(f"{out}/iperf3.json", "w")
        if args.direction == "up":
            # real upload: destination host sends to hBulk
            hBulk.cmd("iperf3 -s -p 5203 -D")
            cmd = f"iperf3 -c {IP['hBulk']} -p 5203 -J" + size
            bulk = dest.popen(cmd, stdout=iperf_file)
        else:
            cmd = f"iperf3 -c {IP[args.dest]} -p 5201 -J" + size
            if args.direction == "both":
                cmd += " --bidir"
            bulk = hBulk.popen(cmd, stdout=iperf_file)

    run_client(hDst, IP["hProbe"], f"{out}/fct.csv", duration=30)

    if bulk:
        try:
            bulk.wait(timeout=120)
        except Exception:
            bulk.kill()
        iperf_file.close()
    time.sleep(3)
    ping.terminate()
    ping_file.close()
    stop_monitors(mons)
    srv.terminate()
    save("tc_after.txt", qdisc_stats(net))
finally:
    for h in net.hosts:
        h.cmd("pkill iperf3")
    net.stop()
print("Done")
