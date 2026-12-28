# Report sections: Motivation and Discussion (Rasha)

## 1. Motivation

When someone at home starts a large download, video calls freeze and online games lag, even on a connection that is sold as fast. The link still has the same speed, but small packets suddenly take much longer to arrive. For interactive applications this delay matters more than the download speed.

The cause is often the buffer in front of the slowest link. A router stores packets that it cannot send yet, and memory is cheap, so many devices have very large buffers. Loss-based TCP keeps sending faster until a packet is dropped, so one download can fill the whole buffer. Every other packet then waits behind it. Gettys and Nichols call this problem bufferbloat [3].

The effect is easy to see in our testbed. Without a download, the median ping was 0.1 ms. With one download and a FIFO queue of 500 packets, it rose to 540 ms on the same 10 Mbps link.

Making the buffer smaller is one possible fix, but the right size depends on the link speed. Another is a smarter queue. CoDel [1] controls the time packets wait, and FQ-CoDel [2] also gives different flows separate queues. In this project we ask: **does FQ-CoDel keep the delay low during a download without losing speed?** We compare FIFO, CoDel and FQ-CoDel in Mininet, with different queue limits, traffic directions, transfer sizes and link speeds.

## Discussion

This section compares our results with what the papers predict. Unless stated otherwise, the values are averages over 5 repeats of each trial's median, for a continuous download on a 10 Mbps link.

**FIFO delay grows with the buffer.** Nichols and Jacobson [1] explain that a long-lived TCP flow creates a standing queue. A full FIFO of L packets should add L × 1.2 ms at 10 Mbps.

| Limit (packets) | Predicted delay | Measured ping (FIFO) |
|---|---|---|
| 20 | 24 ms | 21 ms |
| 50 | 60 ms | 52 ms |
| 100 | 120 ms | 94 ms |
| 200 | 240 ms | 216 ms |
| 500 | 600 ms | 540 ms |

Our results agree with this. The measured values are slightly lower because the queue is not always full: at limit 500 it held about 399 packets (median).

**FQ-CoDel keeps the delay low at every limit.** As expected from RFC 8290 [2], the ping stayed between 1.1 and 1.2 ms at all five limits. Plain CoDel gave about 10 ms, also at every limit. This difference shows what each part does. CoDel keeps the queue short, but the ping still waits in the same queue as the download. FQ-CoDel puts the ping in a different queue, so it hardly waits for the download at all.

**The result holds at other link speeds.** At 5, 10 and 20 Mbps, FIFO with limit 500 gave 1023, 540 and 310 ms, because a slower link needs more time to empty the same buffer. FQ-CoDel gave 1.9, 1.2 and 0.7 ms with the same settings. This supports the argument in [1] that a queue should be controlled by time and not by its length in packets.

**Short flows improve a lot, but do not return to the unloaded time.** The table shows median completion times at limit 500.

| Flow size | No download | FIFO | FQ-CoDel |
|---|---|---|---|
| 10 KB | 13 ms | 753 ms | 26 ms |
| 100 KB | 96 ms | 2154 ms | 185 ms |
| 1 MB | not measured | 8.4 s | 2.0 s |
| 10 MB | not measured | 20.4 s | 19.8 s |

We expected FQ-CoDel to stay close to the unloaded time. This is only partly true: a 100 KB flow was about 12 times faster than with FIFO, but still took about twice as long as on an empty link. The likely reason is that FQ-CoDel shares the link between the flow and the download, so the flow gets about half of the speed. The 10 MB flow gained almost nothing. Small flows mostly need low delay, while large flows mostly need bandwidth, and a queue cannot create more bandwidth.

**Very small buffers did not reduce the speed.** In Section 2 we expected a loss of goodput at limit 20, but we did not see a clear one. FIFO reached 7.6 Mbps at limit 20 and 7.8 Mbps at limit 500, which is within the variation between trials. The likely reason is that our links have almost no delay of their own, so TCP needs very little buffer to keep the link busy. On a real Internet path with a longer round-trip time, a 20-packet buffer could reduce the speed. The small FIFO also had another cost: it lost about 7% of the pings.

**The cost of FQ-CoDel is small.** At limit 500 it dropped more download packets than FIFO (309 against 124), and its goodput was slightly lower (7.4 against 7.8 Mbps). More drops do not mean worse service here. CoDel drops packets early to tell TCP to slow down, and this keeps the queue short. No pings were lost with FQ-CoDel, compared with about 1.5% with FIFO.

**Summary.** Our results agree with the main claims of both papers. A larger FIFO buffer mostly added delay and gave no clear gain in speed. CoDel removed most of this delay, and FQ-CoDel removed almost all of it, for a small cost in goodput. The two differences from our predictions, short flows under FQ-CoDel and goodput at limit 20, can be explained by fair sharing and by the low base delay of our testbed.
