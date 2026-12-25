import argparse, os, subprocess, sys

QDISCS = ["fifo", "codel", "fq_codel"]

def conditions(which):
    # (qdisc, limit, direction, bulk_size, dest, fct_sizes, duration, rate_mbit)
    # E1-E4 use only SMALL probe flows (10, 100 KB): in run 1 the 1 MB / 10 MB
    # "short" flows filled the bottleneck themselves and polluted the baseline.
    c = []
    SMALL, D = "10,100", 30
    if "E1" in which:   # queue type x limit
        for q in QDISCS:
            for L in [20, 50, 100, 200, 500]:
                c.append((q, L, "down", "cont", "hDst", SMALL, D))
    if "E2" in which:   # direction
        for q in QDISCS:
            for L in [100, 500]:
                for d in ["down", "up", "both"]:
                    c.append((q, L, d, "cont", "hDst", SMALL, D))
    if "E3" in which:   # bulk size
        for q in QDISCS:
            for s in ["1M", "10M", "100M", "cont"]:
                c.append((q, 100, "down", s, "hDst", SMALL, D))
    if "E4" in which:   # bulk destination
        for q in QDISCS:
            for dst in ["hDst", "hSink", "hLocal"]:
                c.append((q, 500, "down", "cont", dst, SMALL, D))
    if "E5" in which:   # big flows, ONE size at a time next to the bulk download
        for q in ["fifo", "fq_codel"]:
            for L in [100, 500]:
                for size in ["1000", "10000"]:
                    c.append((q, L, "down", "cont", "hDst", size, 60))
    if "E6" in which:   # link speed: FIFO delay should scale with 1/rate, FQ-CoDel stay flat
        for q in ["fifo", "fq_codel"]:
            for R in [5, 10, 20]:
                c.append((q, 500, "down", "cont", "hDst", SMALL, D, R))
    if "base" in which: # no download at all
        c.append(("fifo", 100, "none", "cont", "hDst", SMALL, D))
    c = [t if len(t) == 8 else t + (10,) for t in c]   # default speed 10 Mbps
    return list(dict.fromkeys(c))   # remove duplicates, keep order

p = argparse.ArgumentParser()
p.add_argument("--exp", default="E1,E2,E3,E4,E5,base")
p.add_argument("--outdir", default="data/run2")
p.add_argument("--repeats", type=int, default=5)
p.add_argument("--dry-run", action="store_true")
args = p.parse_args()

conds = conditions(args.exp.split(","))
total = len(conds) * args.repeats
print(f"{len(conds)} conditions x {args.repeats} repeats = {total} trials")

n = 0
for r in range(1, args.repeats + 1):
    order = conds if r % 2 == 1 else list(reversed(conds))   # alternate order
    for (q, L, d, s, dst, fs, dur, R) in order:
        n += 1
        rate_tag = "" if R == 10 else f"_R{R:g}"   # 10 Mbps keeps the old folder names
        out = f"{args.outdir}/{q}_L{L}_{d}_{s}_{dst}_f{fs.replace(',', '-')}{rate_tag}_r{r}"
        if os.path.exists(f"{out}/tc_after.txt"):
            print(f"[{n}/{total}] skip (already done) {out}")
            continue
        cmd = [sys.executable, "code/run_trial.py", "--qdisc", q, "--limit", str(L),
               "--direction", d, "--bulk-size", s, "--dest", dst, "--run", str(r),
               "--fct-sizes", fs, "--duration", str(dur), "--rate", str(R),
               "--outdir", args.outdir]
        print(f"[{n}/{total}]", " ".join(cmd[1:]))
        if not args.dry_run:
            subprocess.run(["mn", "-c"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(cmd)
            
