# Wireshark / tcpdump analysis: FIFO vs FQ-CoDel at limit 500 (task 22, Mohammad)

**Result:** with FIFO the download's TCP round trip is about 140× longer (median 168 ms vs 1.2 ms), and
TCP recovers from losses mostly by slow timeouts, with 5× more retransmissions than FQ-CoDel.

## Captures

- `tcpdump -i any` on both routers during one 30 s run per queue type, limit 500, download **and** upload
  loaded at the same time (`captures/*.pcap`, kept locally: 11–18 MB each).
- `-i any` records each forwarded packet twice (arriving and leaving), so every analysis first keeps only
  the outgoing copy: `tshark -r X.pcap -Y 'sll.pkttype == 4' -w X_out.pcap`.

## 1. Queue build-up (from `code/sojourn.py`, figures in `results/sojourn_*`)

| Time inside the router, median / p95 | FIFO | FQ-CoDel |
|---|---|---|
| Download packets at r1 | 174.8 / 381.5 ms | 8.0 / 14.2 ms |
| Upload packets at r2 | 155.1 / 416.0 ms | 8.9 / 17.3 ms |
| Ping packets (down / up), median | 277 / 136 ms | 0.43 / 0.14 ms |

## 2. TCP RTT as Wireshark sees it (`w1_rtt_fifo_vs_fqcodel.png`)

Wireshark's `tcp.analysis.ack_rtt` for the download's TCP stream at r1: median **168 ms** (p95 346 ms)
with FIFO, **1.2 ms** (p95 2.6 ms) with FQ-CoDel. Measured at r1, this is the time from a data segment
leaving r1 until its ACK comes back, so it mostly shows the ACKs waiting behind upload data in r2's full
queue (155 ms median sojourn there). FQ-CoDel gives the ACK flow its own queue, so they barely wait.

## 3. Drops and retransmissions (download flow, port 5201, r1 capture)

| | FIFO | FQ-CoDel |
|---|---|---|
| Drops at the routers (tc, down + up) | 825 (131 + 694) | 263 (173 + 90) |
| Retransmissions (Wireshark), total | **1,357** | **279** |
| Fast retransmissions (loss seen from duplicate ACKs) | 12 (1%) | 263 (94%) |
| Spurious retransmissions (data had already arrived) | 262 (19%) | 13 (5%) |
| Remaining: after a retransmission timeout | ~1,080 (80%) | ~3 (1%) |

The r2 capture of the same runs gives the same counts (1,359 and 278).

**Why:** with a full 500-packet FIFO, round trips of 0.2–0.5 s and bursts of losses at the tail mean TCP
mostly cannot recover through fast retransmit and waits for its retransmission timer; about 1 in 5 of
those resends was not needed, because the data was still sitting in the queue. With FQ-CoDel, CoDel drops
a single packet early, the duplicate ACKs come back within a few ms, and TCP resends at once.

## Caveat: VM freezes

The whole VM paused for about 5.7 s twice near the end of the FIFO run (30 s and 36 s) and for about 10 s at
the start of the FQ-CoDel run: no packets were captured, then everything continued. Those periods are left
out of the RTT figure (shaded / cut at 29.5 s).
