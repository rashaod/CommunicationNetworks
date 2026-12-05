# Next steps after the check-in (8.12)

**Read this before you start working on the project.**
These are the extensions we agreed on, based on last year's TA tips.
We add them **after** the 8.12 check-in, and confirm with the TA at the
check-in first. Tick a box (`[x]`) when it's done and push.

## Preliminary results (5.12, 10 Mbps bottleneck, queue limit 500 packets)

| | Ping RTT under load | FCT of a 100 KB flow, median (p95) |
|---|---|---|
| No download | ~0.08 ms | 89.9 ms (99.0 ms) |
| FIFO | ~500–660 ms, 1/20 lost | 2,833.7 ms (5,952.3 ms) |
| FQ-CoDel | ~0.2–2.8 ms, 0 lost | 176.3 ms (250.7 ms) |

Screenshots and CSVs: `data/prelim/`

## What we add, and why

The TA wants us to explain **why** the latency changes, not only show that it does.

1. **Queue backlog** – how many packets/bytes wait in r1's queue over time.
2. **Packet drops** – how many packets each queue type throws away.
3. **Queueing delay (sojourn time)** – how long packets wait inside r1.
   Estimate: backlog bytes × 8 ÷ 10 Mbps. Exact: tcpdump on r1-eth0 vs r1-eth1.
4. **Per-flow stats** – backlog and drops for the download vs the short flows
   (FQ-CoDel: `tc -s class show`; FIFO: from tcpdump, ping loss, iperf3 retransmissions).
5. **A third queue type: plain CoDel** (maybe also PIE), to separate the effect of
   early drops (FIFO → CoDel) from per-flow queues (CoDel → FQ-CoDel).
   75 runs instead of 50. *Confirm with the TA on 8.12 that this is what she meant.*

## Who does what

### Mohammad – router side (`network.py`), by 11.12
- [ ] Add `codel` (and maybe `pie`) as `--qdisc` options
- [ ] Add a queue monitor: sample `tc -s qdisc` on r1 every 0.1 s → CSV
      (time, backlog bytes, backlog packets, drops)
- [ ] For FQ-CoDel, also save per-flow stats (`tc -s class show dev r1-eth1`)
- [ ] tcpdump on r1-eth0 + r1-eth1 to measure exact sojourn time (one run per queue type)

### Rasha – experiments (`run_trial.py`, `run_batch.py`), by 14.12
- [ ] Loop over all queue types (fifo, codel, fq_codel) × 5 limits × 5 repeats
- [ ] Start/stop the queue monitor in every trial and save its CSV next to the other logs
- [ ] Run the short flows (`short_flows.py`) in every trial for FCT

### Layan – analysis (`parse.py`, `plot.py`), by 24.12
- [ ] Parse the queue-monitor CSVs: mean/max backlog, total drops, estimated sojourn time
- [ ] Plots: backlog over time (one run per queue type), drops vs limit, FCT vs limit
- [ ] Per-flow table for FQ-CoDel: download vs short flows

## Reminders
- Work on your own branch, merge into `main` with a pull request as soon as something works.
- `git pull origin main` before you start, so you have everyone's latest code.
- Don't push `.pcap` files (too big) – only the figures/CSVs made from them.
