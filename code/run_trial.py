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
