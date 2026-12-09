# Next steps after the check-in (8.12)

**Read this before you start working on the project.**
Tick a box (`[x]`) when it's done and push. The work plan sheet has the same tasks with dates.

## Preliminary results (5.12, 10 Mbps bottleneck, queue limit 500 packets)

| | Ping RTT under load | FCT of a 100 KB flow, median (p95) |
|---|---|---|
| No download | ~0.08 ms | 89.9 ms (99.0 ms) |
| FIFO | ~500–660 ms, 1/20 lost | 2,833.7 ms (5,952.3 ms) |
| FQ-CoDel | ~0.2–2.8 ms, 0 lost | 176.3 ms (250.7 ms) |

Screenshots and CSVs: `data/prelim/`

---

## 1. What the lecturer asked for at the check-in

Our reading of her requests. **Mohammad emails her on 10.12 to confirm**, especially item D.

**A. Two-way traffic (דו-צדדי).** Today the download only goes one way (hBulk → hDst), and the
ping's reply comes back through an unshaped link. Real home links are busy in both directions.
→ The bottleneck must be shaped **in both directions**, and the bulk traffic must be able to go
**down, up, or both at once**. Ping is already round-trip; with the new topology both of its
directions cross the bottleneck.

**B. hBulk connects straight to the router.** The switch s1 isn't needed.

**C. Short flows of different sizes.** Measure FCT for several sizes (10 KB, 100 KB, 1 MB, 10 MB)
and discuss the pros and cons: small flows mostly wait for round trips (latency), large flows
mostly need bandwidth. Expected: FQ-CoDel helps small flows a lot; for large flows the gain is
smaller, because they share the link fairly with the bulk flow.

**D. The bulk flow doesn't have to go to the same destination.** A download to *another* host
still hurts the real-time traffic if it crosses the same bottleneck. So we compare three cases:
1. bulk → **hDst** (same host as the real-time traffic) – what we do now
2. bulk → **hSink**, another host behind the same bottleneck → should hurt just as much
3. bulk that **does not cross the bottleneck** → should not hurt at all (control)
This shows the problem is the **shared link/queue**, not the shared destination.

**E. Downloads of different sizes → effect on drops.** Run bulk transfers of different total sizes
(e.g. 1 MB, 10 MB, 100 MB, and a continuous 30 s download) and compare drops (and RTT).
Short downloads end while TCP is still in slow start, long ones keep the queue full.

## 2. New topology (dumbbell)

```
hBulk  (10.0.1.1) ──┐                      ┌── hDst  (10.0.2.1)  real-time receiver
                    r1 ══(10 Mbps, both ways)══ r2
hProbe (10.0.1.2) ──┘                      └── hSink (10.0.2.2)  second bulk receiver
```
- No switches. The r1 ↔ r2 link is the bottleneck: r1 → r2 is "download", r2 → r1 is "upload".
- The same queue type and limit are set on **both** ends (r1-eth to r2, and r2-eth to r1).
- Case D3 (bulk not crossing the bottleneck): bulk between two hosts on the same side, e.g. hBulk → hProbe's side, or an extra host on r1.

## 3. TA tips (from last year) – still planned

1. **Queue backlog** over time (packets/bytes) – `tc -s qdisc` every 0.1 s.
2. **Packet drops** per queue type.
3. **Queueing delay (sojourn time)** – estimate: backlog bytes × 8 ÷ 10 Mbps; exact: tcpdump on both sides of the router.
4. **Per-flow stats** – FQ-CoDel: `tc -s class show`; FIFO: tcpdump, ping loss, iperf3 retransmissions.
5. **Plain CoDel as a third queue type** – separates early drops (FIFO → CoDel) from per-flow queues (CoDel → FQ-CoDel).

## 4. Experiments

Each condition: 5 repeats, alternating order, ping + short flows (all sizes, in turn) run in every trial.

| | What changes | Fixed | Answers |
|---|---|---|---|
| **E1 – main** | queue: FIFO / CoDel / FQ-CoDel × limit 20, 50, 100, 200, 500 | bulk down, continuous, to hDst | Does FQ-CoDel fix bufferbloat? |
| **E2 – direction** | bulk down / up / both × queue type | limit 100 and 500 | Two-way traffic (A) |
| **E3 – bulk size** | 1 MB / 10 MB / 100 MB / continuous × queue type | limit 100, bulk down | Drops vs download size (E) |
| **E4 – destination** | bulk → hDst / hSink / not crossing the bottleneck × queue type | limit 500, bulk down | Shared link vs shared host (D) |

FCT per flow size (C) comes from every trial, since the short flows cycle through all sizes.

## 5. Who does what

### Mohammad – network (`network.py`, `short_flows.py`)
- [ ] 10.12 – Email the lecturer our reading of A–E and ask her to confirm
- [ ] 12.12 – Dumbbell topology (r1 ═ r2, hSink), bottleneck shaped in both directions
- [ ] 13.12 – Queue monitor on both directions (backlog, drops) + `codel` option
- [ ] 14.12 – Short flows: several sizes, download and upload direction
- [ ] 18.12 – tcpdump on the bottleneck, both directions (FIFO vs FQ-CoDel, limit 500)
- [ ] 25.12 – Wireshark analysis + 1 figure

### Rasha – experiments (`code/run_trial.py`, batch runner)
- [ ] 16.12 – Trial options: bulk direction, bulk size, bulk destination; use `short_flows.py` for FCT
      (one FCT method for everyone – `short_flows.py` measures one clean HTTP download per flow)
- [ ] 17.12 – Batch runner for E1–E4
- [ ] 21.12 – Run everything + baseline, push raw data

### Layan – analysis (`code/analysis/`)
- [ ] Merge `layan-analysis` into `main` (parser reads `run_trial.py` folders)
- [ ] 22.12 – Parser + plots for the new dimensions: FCT vs flow size, drops vs bulk size,
      down / up / both, bulk destination, queue backlog over time
- [ ] 24.12 – Final plots for all queue types (mean ± std)

## Reminders
- Work on your own branch, merge into `main` with a pull request as soon as something works.
- `git pull origin main` before you start, so you have everyone's latest code.
- Don't push `.pcap` files (too big) – only the figures/CSVs made from them.
