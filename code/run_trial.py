import argparse, os, sys, time
sys.path.insert(0, ".")
from network import build_net, disable_offloads, set_queue

p = argparse.ArgumentParser()
p.add_argument("--qdisc", choices=["fifo","fq_codel"], default="fifo")
p.add_argument("--limit", type=int , default=1000)
p.add_argument("--run", type=int , default=1)
args = p.parse_args()

out = f"data/{args.qdisc}_L{args.limit}_r{args.run}"
os.makedirs(out, exist_ok=True)
print("Saving to", out)

def save(name, text):
	with open(f"{out}/{name}", "w") as f:
		f.write(text)

net = build_net()
net.start()
try:
	disable_offloads(net)
	save("tc_before.txt", set_queue(net["r1"],args.qdisc, args.limit))
	hBulk, hProbe, hDst = net["hBulk"], net["hProbe"], net["hDst"]
	
	hDst.cmd("iperf3 -s -p 5201 -D")
	hDst.cmd("iperf3 -s -p 5202 -D")
	time.sleep(5)
	
	ping_file = open(f"{out}/ping.txt", "w")
	ping = hProbe.popen("ping -i 0.2 -D 10.0.2.1", stdout=ping_file)
	time.sleep(5)
	
	iperf_file = open(f"{out}/iperf3.json", "w")
	bulk = hBulk.popen("iperf3 -c 10.0.2.1 -p 5201 -t 30 -J" , stdout=iperf_file)
	sf = open(f"{out}/short_flows.csv" , "w")
	sf.write("t_start,duration_S\n")
	while bulk.poll() is None:
		t0 = time.time()
		hProbe.cmd("iperf3 -c 10.0.2.1 -p 5202 -n 100k")
		sf.write(f"{t0:.3f},{time.time()-t0:.3f}\n")
		time.sleep(2)
	sf.close() 
	time.sleep(5)
	
	ping.terminate()
	ping_file.close()
	iperf_file.close()
	save("tc_after.txt", net["r1"].cmd("tc -s qdisc show dev r1-eth1"))
finally:
	hDst.cmd("pkill iperf3")
	net.stop()
print("Done")
