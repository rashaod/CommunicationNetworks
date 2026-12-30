# Report section: Results

## 4. Results

Unless stated otherwise, each value is the mean ± standard deviation over 5 repeats of that trial's median, for a continuous download on the 10 Mbps link. With no download, the median ping was 0.10 ms, a 10 KB flow took 13 ms and a 100 KB flow took 96 ms.

### 4.1 Queue type and buffer size (E1)

**Table 1. Median ping RTT during the download (ms)**

| Limit (packets) | FIFO | CoDel | FQ-CoDel |
|---|---|---|---|
| 20 | 21.4 ± 0.8 | 10.6 ± 0.8 | 1.05 ± 0.12 |
| 50 | 52.2 ± 2.5 | 10.5 ± 0.9 | 1.19 ± 0.33 |
| 100 | 94.4 ± 3.7 | 10.4 ± 0.6 | 1.18 ± 0.26 |
| 200 | 215.7 ± 14.2 | 10.7 ± 0.9 | 1.15 ± 0.30 |
| 500 | 540.4 ± 45.1 | 10.3 ± 0.7 | 1.21 ± 0.23 |

FIFO's RTT grew almost in proportion to the buffer, from 21 ms at 20 packets to 540 ms at 500 (Figure 2). CoDel and FQ-CoDel stayed flat, at about 10 ms and 1 ms. At limit 500, FIFO's ping was about 450 times longer than FQ-CoDel's. The slowest pings follow the same order: the 95th percentile at limit 500 was 870 ms with FIFO, 37 ms with CoDel and 9 ms with FQ-CoDel.

![Figure 2](../results/run2/e1_rtt_vs_limit.png)

*Figure 2. Median ping RTT against queue limit (log scales). The dotted line is the delay of a full FIFO, limit × 1.2 ms.*

Figure 3 shows one FIFO trial and one FQ-CoDel trial over time. The FIFO queue took about 10 s to fill, and the ping rose with it. With FQ-CoDel the queue held only a few packets for the whole download.

![Figure 3](../results/run2/d1_timeline.png)

*Figure 3. Ping RTT (top) and packets waiting at r1 (bottom) during one trial, limit 500.*

**Short flows.** At limit 500, a 100 KB flow took 2154 ± 505 ms with FIFO, 172 ± 29 ms with CoDel and 185 ± 16 ms with FQ-CoDel. A 10 KB flow took 753 ± 196, 34 ± 7 and 26 ± 8 ms. FIFO's times mostly grew with the limit, while the other two hardly changed (Figure 4). The exception is the 10 KB flow with FIFO, which was slower at limit 20 (352 ms) than at limit 50 (114 ms). At limit 20 FIFO also lost 6.7% of the pings, so lost packets are the likely reason.

![Figure 4](../results/run2/e1_fct_vs_limit.png)

*Figure 4. Median completion time of 10 KB and 100 KB flows against queue limit.*

**Goodput and drops.** Download goodput was similar for all queue types. Averaged over the five limits it was 7.7 Mbps with FIFO, 7.4 with CoDel and 7.3 with FQ-CoDel, and single trials varied by about 0.5 Mbps. CoDel and FQ-CoDel dropped more packets: 305 and 309 per trial at limit 500, against 124 with FIFO. FQ-CoDel lost no pings at any limit in E1.

### 4.2 Traffic direction (E2)

**Table 2. Median ping RTT at limit 500 (ms)**

| Bulk direction | FIFO | CoDel | FQ-CoDel |
|---|---|---|---|
| Download | 540 ± 45 | 10.3 ± 0.7 | 1.2 ± 0.2 |
| Upload | 512 ± 62 | 10.7 ± 0.9 | 1.3 ± 0.3 |
| Both | 342 ± 108 | 22.9 ± 0.8 | 2.5 ± 0.5 |

An upload delayed the ping about as much as a download. With traffic in both directions, CoDel and FQ-CoDel roughly doubled, as expected when the ping crosses two busy queues. FIFO did not double. Its RTT was lower than in one direction, and it varied a lot between repeats (205 to 448 ms). The queue logs agree: the median backlog was 225 packets at r1 and 91 at r2, compared with 399 at r1 for a download alone. We did not test the cause. One possible reason is that each transfer's ACKs wait behind the other transfer's data, which slows both senders. At limit 100 FIFO showed the same pattern, with 79 ms for both directions against 94 ms for a download.

### 4.3 Download size (E3)

**Table 3. Packets dropped at r1 per trial, and FIFO's median RTT (limit 100)**

| Download size | Drops, FIFO | Drops, CoDel | Drops, FQ-CoDel | RTT, FIFO (ms) |
|---|---|---|---|---|
| 1 MB | 1 | 12 | 15 | 57 ± 27 |
| 10 MB | 45 | 116 | 119 | 87 ± 5 |
| 100 MB | 189 | 1091 | 1030 | 105 ± 7 |
| Continuous, 30 s | 92 | 312 | 307 | 94 ± 4 |

Longer downloads dropped more packets with every queue type. The 100 MB download has the most drops partly because it runs for about 100 s. CoDel and FQ-CoDel dropped more than FIFO at every size, but their RTT stayed near 10 ms and 1 ms. The 1 MB row is the least certain: the transfer lasts about 1 s, and only 3 of its 5 FIFO trials had any ping during it.

### 4.4 Download destination (E4)

At limit 500 with FIFO, the ping to hDst took 540 ± 45 ms when the download also went to hDst, and 560 ± 24 ms when it went to hSink, another host behind the same link. When the download went to hLocal and did not cross the bottleneck, the ping was 0.06 ms, about the same as with no download (0.10 ms). The delay therefore comes from sharing the link's queue and not from sharing the destination host. With hSink, CoDel (9.7 ms) and FQ-CoDel (1.0 ms) were as low as with hDst.

### 4.5 Larger flows (E5) and link speed (E6)

**Table 4. Median completion time of a larger flow next to the download (s)**

| Flow size | Limit | FIFO | FQ-CoDel |
|---|---|---|---|
| 1 MB | 100 | 2.3 ± 0.3 | 1.8 ± 0.1 |
| 1 MB | 500 | 8.4 ± 1.1 | 2.0 ± 0.1 |
| 10 MB | 100 | 19.4 ± 3.4 | 19.6 ± 0.8 |
| 10 MB | 500 | 20.4 ± 1.4 | 19.8 ± 0.7 |

FQ-CoDel made the 1 MB flow about 4 times faster at limit 500, but it did not change the median time of the 10 MB flow. It did make that time more regular between repeats.

**Table 5. Median ping RTT at different link speeds, limit 500 (ms)**

| Link speed | Full FIFO, calculated | FIFO | FQ-CoDel |
|---|---|---|---|
| 5 Mbps | 1200 | 1023 ± 13 | 1.9 ± 0.2 |
| 10 Mbps | 600 | 540 ± 45 | 1.2 ± 0.2 |
| 20 Mbps | 300 | 310 ± 34 | 0.7 ± 0.1 |

With the same 500-packet limit, FIFO's delay was about twice as long each time the speed was halved. FQ-CoDel stayed below 2 ms at all three speeds.

### 4.6 Packet-level analysis

*[Mohammad's packet-level analysis and Wireshark figure go here, from `methodology_limitations.md`.]*
