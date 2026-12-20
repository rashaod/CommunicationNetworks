import argparse, os, subprocess, sys

QDISCS = ["fifo", "codel", "fq_codel"]

def conditions(which):
    c = []   # (qdisc, limit, direction, bulk_size, dest)
    if "E1" in which:   # queue type x limit
        for q in QDISCS:
            for L in [20, 50, 100, 200, 500]:
                c.append((q, L, "down", "cont", "hDst"))
    if "E2" in which:   # direction
        for q in QDISCS:
            for L in [100, 500]:
                for d in ["down", "up", "both"]:
                    c.append((q, L, d, "cont", "hDst"))
    if "E3" in which:   # bulk size
        for q in QDISCS:
            for s in ["1M", "10M", "100M", "cont"]:
                c.append((q, 100, "down", s, "hDst"))
    if "E4" in which:   # bulk destination
        for q in QDISCS:
            for dst in ["hDst", "hSink", "hLocal"]:
                c.append((q, 500, "down", "cont", dst))
    if "base" in which: # no download at all
        c.append(("fifo", 100, "none", "cont", "hDst"))
    return list(dict.fromkeys(c))   # remove duplicates, keep order

p = argparse.ArgumentParser()
p.add_argument("--exp", default="E1,E2,E3,E4,base")
p.add_argument("--repeats", type=int, default=5)
p.add_argument("--dry-run", action="store_true")
args = p.parse_args()

conds = conditions(args.exp.split(","))
total = len(conds) * args.repeats
print(f"{len(conds)} conditions x {args.repeats} repeats = {total} trials")

n = 0
for r in range(1, args.repeats + 1):
    order = conds if r % 2 == 1 else list(reversed(conds))   # alternate order
    for (q, L, d, s, dst) in order:
        n += 1
        out = f"data/{q}_L{L}_{d}_{s}_{dst}_r{r}"
        if os.path.exists(f"{out}/tc_after.txt"):
            print(f"[{n}/{total}] skip (already done) {out}")
            continue
        cmd = [sys.executable, "code/run_trial.py", "--qdisc", q, "--limit", str(L),
               "--direction", d, "--bulk-size", s, "--dest", dst, "--run", str(r)]
        print(f"[{n}/{total}]", " ".join(cmd[1:]))
        if not args.dry_run:
            subprocess.run(["mn", "-c"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(cmd)
            
