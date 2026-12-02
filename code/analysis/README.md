# Analysis: parser and plots (Layan)

Two scripts turn the raw logs of the trials into numbers and figures.

```
data/raw/<trial>/...   --parse_trials.py-->   data/results/trials.csv   (one row per trial)
                       --plot_results.py-->   data/results/plots/*.png + summary.csv
```

```bash
pip install -r requirements.txt            # pandas, matplotlib
python3 code/analysis/parse_trials.py data/raw -o data/results/trials.csv --warmup 2
python3 code/analysis/plot_results.py data/results/trials.csv -o data/results/plots
python3 tests/test_parser.py               # unit tests for the parser
```

## What the trial script must save (one folder per trial)

The folder name, or a `meta.json` inside it, tells the parser the condition:

| Folder name example | Meaning |
| --- | --- |
| `fifo_limit100_rep3` | pfifo, limit 100 packets, 3rd repeat |
| `fq_codel_limit500_rep1` | fq_codel, limit 500 packets, 1st repeat |
| `baseline_rep2` | no bulk download (unloaded baseline), 2nd repeat |

`meta.json` (optional, wins over the folder name):
`{"qdisc": "fq_codel", "limit": 500, "repeat": 1, "loaded": true}`

Files inside the folder:

| File | Command that produces it | Used for |
| --- | --- | --- |
| `ping.txt` | `hProbe ping -i 0.2 -c 150 <hDst> > ping.txt` | RTT median, p95, loss |
| `fct.csv` | short-flow loop on hDst, e.g. a line `start_s,fct_s,status` per flow with `curl -w '%{time_total}'` | FCT median, p95, failed flows |
| `iperf3.json` | `hBulk iperf3 -c <hDst> -t 30 -i 1 -J > iperf3.json` | goodput, retransmissions |
| `tc_before.txt`, `tc_after.txt` | `r1 tc -s qdisc show dev <r1 bottleneck if>` | drops at the bottleneck qdisc |

The FCT file can also be plain text with one number (seconds) per line;
lines that contain FAIL / timeout count as failed flows. A column name with
`_ms` is read as milliseconds.

Missing files only leave the matching columns empty, so a partial trial still parses.

## Output columns (trials.csv)

| Column | Unit | Meaning |
| --- | --- | --- |
| `rtt_median_ms`, `rtt_p95_ms` | ms | ping RTT after the warm-up |
| `rtt_inflation_ms` | ms | median RTT minus the median of the baseline trials |
| `ping_loss_pct` | % | ping packets lost |
| `fct_median_ms`, `fct_p95_ms`, `fct_failed` | ms, count | 100 KB short-flow completion time |
| `goodput_mbps` | Mbps | iperf3 bytes received / test time (receiver side) |
| `goodput_steady_mbps` | Mbps | mean of 1-second intervals after the warm-up |
| `tcp_retransmits` | count | iperf3 sender retransmissions |
| `qdisc_dropped`, `qdisc_drop_pct` | count, % | drops in the leaf qdisc (after minus before) |

`--warmup 2` drops the first 2 s of ping samples and iperf3 intervals,
while TCP is still in slow start and the queue is not yet full.

## Test bench (tests/netns_bench.sh)

A small copy of our topology built directly from Linux network namespaces
(the same building blocks Mininet uses). It exists so the parser and plots
could be tested on real logs before the Mininet scripts were ready. It is
not the official experiment; the real data comes from the Mininet scripts.

```bash
sudo tests/netns_bench.sh data_bench/raw fifo 100 1 30   # one trial
sudo tests/run_bench_fifo.sh data_bench/raw              # 5 FIFO limits x 3 + baseline
```
