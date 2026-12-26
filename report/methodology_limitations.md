# Report sections — Methodology and Limitations (Mohammad)

Dec 26, 2026 · @Mohammad Abu Saleh

Draft of task 23 (Design / Methodology + Limitations & future work) for the Group 10 bufferbloat report, plus the packet-level analysis from task 22. About 2–2.5 pages of the 6–10 page report.

## 3. Methodology

### 3.1 Testbed and topology

All experiments run in Mininet 2.3 inside a VirtualBox VM (Ubuntu 24.04, 2 vCPUs) on a Windows laptop. Mininet creates each host and router as a Linux network namespace connected by virtual Ethernet links, so the hosts run real, unmodified Linux programs and the routers use the real Linux kernel’s TCP and queueing code.

The network is a dumbbell (Figure 1). Three hosts sit on the server side of router r1: hBulk (10.0.1.1), the source of the bulk transfer; hProbe (10.0.3.1), which sends the ping probes and serves the short flows; and hLocal (10.0.5.1), a control host whose traffic never crosses the bottleneck. Two hosts sit on the home side of router r2: hDst (10.0.2.1), the receiver we measure, and hSink (10.0.4.1), a second receiver. The routers are Linux hosts with IP forwarding enabled; there are no switches.

*\[Figure 1: the topology diagram from the explainer / results summary.\]*

### 3.2 Bottleneck and queue configuration

The r1–r2 link is the only bottleneck. On both of its egress interfaces (r1-eth1 for the download direction, r2-eth0 for the upload direction) we install a two-level `tc` hierarchy:

- an **HTB** root class that limits the rate to 10 Mbps (5 and 20 Mbps in E6), and
- a **leaf queue discipline** under it, which is the variable under test: `pfifo` (drop-tail FIFO), `codel`, or `fq_codel`, each with a `limit` of 20, 50, 100, 200 or 500 packets. CoDel and FQ-CoDel use their Linux defaults (target 5 ms, interval 100 ms; FQ-CoDel with 1024 flow queues).

Because HTB holds packets only in the leaf, the leaf decides which packet waits, which is sent next and which is dropped. All other links are unshaped. We disable TSO, GSO and GRO on every interface, so that one queued packet is one 1500-byte Ethernet frame and the `limit` means what it says. With this setup a full FIFO adds a predictable delay of limit × 1500 B × 8 ÷ rate, i.e. 1.2 ms per packet at 10 Mbps (600 ms at limit 500).

In E4 the hBulk → hLocal transfer crosses only r1’s link to hLocal (r1-eth3). To make it as heavy as the other transfers without touching the bottleneck, that link is also shaped to 10 Mbps with its own FIFO.

### 3.3 Traffic and measurements

Each trial runs one bulk transfer and measures, at the same time, how it affects small traffic that shares the bottleneck.

- **Bulk transfer.** One iperf3 TCP flow (Linux default, Cubic) from hBulk to the destination, either for 30 s or for a fixed size (1, 10 or 100 MB). For uploads the destination sends to hBulk; for two-way traffic we use `iperf3 --bidir`.
- **Latency probe.** `ping -D` from hProbe to hDst every 0.2 s. The request crosses r1’s queue and the reply crosses r2’s, so a full queue in either direction shows up in the RTT.
- **Short flows (FCT).** A small HTTP server on hProbe serves files of fixed size; a client on hDst downloads one every second, each over a new TCP connection, and logs its flow completion time. We use 10 KB and 100 KB files, which finish in milliseconds on an idle link, so they measure the queue without filling it. Larger flows (1 and 10 MB) are tested separately in E5.
- **Queue state.** A monitor reads `tc -s qdisc` on both bottleneck interfaces every 0.1 s and logs the backlog (bytes and packets) and the drop counter. The totals before and after each trial are saved as well.

Every trial saves nine files: the ping log, the FCT log, the iperf3 JSON report, the two queue logs, FQ-CoDel’s per-flow statistics for each direction, and the `tc` statistics before and after.

**Metrics.** We report each trial’s median and 95th-percentile ping RTT while the bulk transfer runs (skipping its first 2 s of slow start), the median FCT per flow size, the bulk goodput from iperf3, and the number of packets dropped by each leaf queue.

### 3.4 Experiments

Each experiment changes one factor and keeps the rest at the defaults (10 Mbps, continuous download hBulk → hDst, 10 KB and 100 KB probes).

| Experiment | Varied | Fixed | Question |
| --- | --- | --- | --- |
| E1 | Queue type × limit 20–500 | download | Does a bigger buffer add delay, and does the queue type fix it? |
| E2 | Download / upload / both | limit 100 and 500 | Does it happen in both directions? |
| E3 | Bulk size 1 MB, 10 MB, 100 MB, endless | limit 100 | How do drops and delay depend on the transfer’s size? |
| E4 | Destination hDst / hSink / hLocal | limit 500 | Is it the shared link or the shared host? |
| E5 | One 1 MB or 10 MB flow next to the bulk, 60 s | FIFO and FQ-CoDel, limit 100 and 500 | How do larger flows fare? |
| E6 | Link rate 5, 10, 20 Mbps | FIFO and FQ-CoDel, limit 500 | Does the effect scale with the rate? |
| Baseline | No bulk transfer | FIFO, limit 100 | The unloaded reference |

E2–E5 follow the lecturer’s requests at the check-in (two-way traffic, flows of different sizes, transfers of different sizes, a transfer to another destination); E6 was added to test CoDel’s claim that it controls delay independently of the link rate.

### 3.5 Procedure and repeats

`run_trial.py` runs one trial: it builds a fresh network, sets the queue, starts the servers and the queue monitor, starts ping, and 5 s later starts the bulk transfer and the short flows together. It stops everything 3 s after the transfer ends and saves the logs. `run_batch.py` runs all 51 setups of E1–E5 and the baseline 5 times each, plus 4 new setups for E6 (the 10 Mbps setups are shared with E1). It alternates the order (forward in odd repeats, backward in even ones), so a slow period of the host machine does not always hit the same setups, and cleans Mininet (`mn -c`) before each trial. In total 275 trials were used.

### 3.6 Analysis

`parse_run2.py` reads every trial folder into one table (one row per trial), and the plotting scripts compute the mean and standard deviation of each metric over the 5 repeats. Two corrections are applied:

- **VM freezes.** The VM occasionally paused completely for several seconds (Section 5). A freeze shows as a gap of more than 1 s between consecutive ping timestamps. Pings that were in flight during a freeze, and short flows that overlapped one, are left out; goodput and transfer time are reported only for trials without a freeze during the transfer. The 60 trials that froze in the first pass were rerun.
- **Measurement window.** RTT is taken only while the bulk transfer runs. The bulk start is taken from the ping timestamps (5 s after the first ping), because iperf3 stores its start time in whole seconds only.

## Packet-level analysis (to place in the Results section)

Packet captures explain why FIFO’s RTT grows: packets spend 175 ms (median) inside r1’s FIFO queue against 8 ms with FQ-CoDel, and TCP recovers from FIFO’s losses mostly by slow timeouts.

**Captures.** We ran `tcpdump -i any` on both routers during one 30 s run per queue type (limit 500, download and upload loaded at the same time). Because `-i any` records each forwarded packet twice, arriving and leaving, every analysis keeps only the outgoing copy (`sll.pkttype == 4`). `sojourn.py` matches the two copies of each packet (by addresses, ports, IP ID and TCP sequence or ICMP ID) to measure how long it stayed in the router.

|  | FIFO | FQ-CoDel |
| --- | --- | --- |
| Download packets in r1, median / p95 | 174.8 / 381.5 ms | 8.0 / 14.2 ms |
| Upload packets in r2, median / p95 | 155.1 / 416.0 ms | 8.9 / 17.3 ms |
| Ping packets (down / up), median | 277 / 136 ms | 0.43 / 0.14 ms |
| Download flow’s TCP RTT at r1 (Wireshark), median / p95 | 168 / 346 ms | 1.2 / 2.6 ms |
| Drops (tc, down + up) | 825 | 263 |
| Retransmissions (Wireshark), total | 1,357 | 279 |
| … fast retransmissions | 12 (1%) | 263 (94%) |
| … spurious retransmissions | 262 (19%) | 13 (5%) |

**Interpretation.** With FIFO, the download’s own packets wait as long as the ping does, and the wait is set by the buffer. Wireshark’s RTT for the download (measured at r1, so after r1’s queue) is mostly the time its ACKs spend behind upload data in r2’s full queue; with FQ-CoDel the ACKs have their own flow queue and barely wait. The retransmissions show a second cost: with 0.2–0.5 s round trips and bursts of tail drops, TCP rarely recovers by fast retransmit and mostly waits for its retransmission timer, and about one in five FIFO retransmissions was spurious, resending data that was still in the queue. With FQ-CoDel, CoDel drops a single packet early, the duplicate ACKs return within milliseconds, and 94% of losses are repaired by fast retransmit.

*\[Figure: W1, Wireshark RTT FIFO vs FQ-CoDel (`results/wireshark/w1_rtt_fifo_vs_fqcodel.png`).\]*

## 5. Limitations

Our results agree with theory and with each other, but they come from an emulated network on one laptop, which limits how far they generalise.

- **VM freezes.** The VM occasionally paused completely for 2–26 s, which the guest kernel reported as soft lockups, most likely because the host did not schedule its virtual CPUs. During a freeze nothing in the guest runs: ping sends nothing, the queue monitor takes no samples, and r1 forwards almost no packets (about 146 in 15 s instead of about 12,500); afterwards everything resumes where it stopped. We detect freezes from ping timestamps and exclude the affected samples (78 pings and 23 short flows), and we reran the 60 trials that froze. 27 of 270 loaded trials still froze at least once during the transfer, most often as a fixed-size transfer ended.
- **Goodput below the link rate.** iperf3 measured about 7–8 Mbps on the 10 Mbps link for every queue type. Part of the gap is ping, the probe flows and TCP/IP headers sharing the link. The rest is probably slow start and freezes; we did not isolate it. Since all queue types are equally affected, the comparisons hold.
- **Rates above 20 Mbps.** At 50 Mbps the VM delivered only 26–34 Mbps, so the CPU, not our queue, was the bottleneck; those trials are excluded. At 5 and 20 Mbps goodput was also below the set rate, although FIFO’s delay matched the set rate, showing the queue drained at that rate.
- **One flow pattern.** We test a single long-lived Cubic flow against small probes. Real home traffic mixes many flows, other congestion controls (BBR, which keeps its own queue short) and bursty applications, and wireless links whose rate changes.
- **Few samples in short transfers.** A 1 MB transfer ends in about 1 s, so E3’s 1 MB trials have only 0–10 ping samples each and the widest spread.
- **FIFO at limit 20.** A 20-packet buffer drops about 7% of pings and some connection set-ups. A dropped SYN waits 1 s before it is retried, which inflates short-flow times at that limit.
- **One capture run per queue type.** The packet-level analysis is based on one capture per queue type, while all other results use 5 repeats.

## 6. Future work

- **Other congestion controls.** Repeat E1 with BBR, which estimates the bottleneck rate and tries not to build a queue, to see how much of FQ-CoDel’s benefit a smarter sender alone would give.
- **PIE.** `network.py` already supports PIE, the AQM used in DOCSIS cable modems; adding it to E1 would compare the two standard AQMs.
- **Many flows.** Several competing bulk flows, and a mix of web, video and gaming traffic, to test FQ-CoDel’s fairness and the limits of its 1024 flow queues.
- **Real hardware.** Run the same scripts on bare-metal Linux or on a real router (for example OpenWrt, which ships FQ-CoDel), which would also remove the VM freezes and the rate limit seen above 20 Mbps.
- **Variable rates.** Wi-Fi and cellular links change rate over time; a fixed-length FIFO then gives a changing delay, which is where time-based AQMs like CoDel should help most.
