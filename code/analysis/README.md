# Analysis: parser and plots (Layan)

Two scripts turn the raw logs of the trials into numbers and figures.

```
data/<qdisc>_L<limit>_r<run>/...  --parse_trials.py-->  results/trials.csv   (one row per trial)
                                  --plot_results.py-->  results/plots/*.png + summary.csv
```

Run from the repo root, after `code/run_trial.py` (Rasha) has filled `data/`:

```bash
pip install -r requirements.txt            # pandas, matplotlib
python3 code/analysis/parse_trials.py data -o results/trials.csv --warmup 2
python3 code/analysis/plot_results.py results/trials.csv -o results/plots
python3 tests/test_parser.py               # unit tests for the parser
```

`data/bench_netns`, `data/prelim` and `data/results` are skipped
(`--exclude` to change). The old bench data still parses on its own:
`parse_trials.py data/bench_netns/raw -o data/bench_netns/results/trials.csv`.

## What the parser reads (formats of the team's scripts)

The folder name gives the condition, as `run_trial.py` writes it:

| Folder name | Meaning |
| --- | --- |
| `fifo_L100_r3` | pfifo, limit 100 packets, run 3 |
| `fq_codel_L500_r1` | fq_codel, limit 500, run 1 |
| `codel_L50_r2` | plain CoDel (planned 3rd queue type) |
| `baseline_r2` | no bulk download (only the netns bench makes these) |

An optional `meta.json` wins over the folder name:
`{"qdisc": "fq_codel", "limit": 500, "repeat": 1, "loaded": true}`

| File | Written by | Used for |
| --- | --- | --- |
| `ping.txt` | `run_trial.py`: `hProbe ping -i 0.2 -D 10.0.2.1` | RTT median/p95, loss, idle RTT |
| `iperf3.json` | `run_trial.py`: `hBulk iperf3 -c 10.0.2.1 -p 5201 -t 30 -J` | goodput, retransmissions, load window |
| `short_flows.csv` | `run_trial.py` loop: `t_start,duration_S` (Unix time, seconds) | FCT |
| `fct.csv` | `short_flows.py client` (Mohammad): `start_s,fct_ms,bytes,error` | FCT, failed flows |
| `tc_before.txt`, `tc_after.txt` | `set_queue()` / `tc -s qdisc show dev r1-eth1` | drops in the leaf qdisc |
| `queue*.csv` | queue monitor (planned, NEXT_STEPS) | mean/max backlog, sojourn estimate |

**Load window.** `ping -D` puts a Unix timestamp on every reply and
`iperf3.json` has the start time of the download (`start.timestamp.timesecs`).
The loaded RTT uses only pings sent between download start + warm-up and the
end of the download; pings sent in the 5 s before the download give the idle
RTT of the same trial (`rtt_idle_median_ms`), so no separate baseline run is
needed. Without timestamps the parser falls back to `icmp_seq × 0.2 s`.

**Short flows.** A flow with a non-empty `error`, `bytes` = 0 or a failed
`status` counts in `fct_failed`, not in the FCT statistics. Only flows that
start after the warm-up and before the end of the download are used.

**Queue monitor.** The format is not fixed yet. Columns are found by name:
`backlog` + `bytes`, `backlog` + `pkts`, and `drops` (cumulative), e.g.
`time_s,backlog_bytes,backlog_pkts,drops`. Sojourn estimate = mean backlog bytes × 8 ÷ 10 Mbps.

Missing files only leave the matching columns empty, so a partial trial still parses.

## Output columns (trials.csv)

| Column | Unit | Meaning |
| --- | --- | --- |
| `rtt_median_ms`, `rtt_p95_ms` | ms | ping RTT after the warm-up |
| `rtt_idle_median_ms` | ms | ping RTT in the 5 s before the download started |
| `rtt_inflation_ms` | ms | loaded median RTT minus the idle RTT (or the baseline trials) |
| `ping_loss_pct` | % | ping packets lost |
| `fct_median_ms`, `fct_p95_ms`, `fct_failed` | ms, count | 100 KB short-flow completion time |
| `goodput_mbps` | Mbps | iperf3 bytes received / test time (receiver side) |
| `goodput_steady_mbps` | Mbps | mean of 1-second intervals after the warm-up |
| `tcp_retransmits` | count | iperf3 sender retransmissions |
| `qdisc_dropped`, `qdisc_drop_pct` | count, % | drops in the leaf qdisc (after minus before) |
| `q_backlog_mean_pkts`, `q_backlog_max_pkts`, `q_sojourn_est_ms`, `q_drops` | pkts, ms, count | from the queue monitor, when present |

`--warmup 2` drops the first 2 s of ping samples and iperf3 intervals,
while TCP is still in slow start and the queue is not yet full.

## Test bench (tests/netns_bench.sh)

A small copy of our topology built directly from Linux network namespaces
(the same building blocks Mininet uses). It exists so the parser and plots
could be tested on real logs before the Mininet scripts were ready. It is
not the official experiment; the real data comes from the Mininet scripts.

```bash
sudo tests/netns_bench.sh data_bench/raw fifo 100 1 30   # one trial -> data_bench/raw/fifo_L100_r1
sudo tests/run_bench_fifo.sh data_bench/raw              # 5 FIFO limits x 3 + baseline
```

It follows the same steps as `run_trial.py` (5 s idle ping, 30 s iperf3 on
port 5201, 5 s idle) and runs Mohammad's `short_flows.py` for the short
flows, so its folders look like the real ones. The data in
`data/bench_netns/` was made with the older version (folder names
`fifo_limit100_rep1`, `fct.csv` as `start_s,fct_s,status`), which still parses.
