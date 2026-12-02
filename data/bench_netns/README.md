# Test-bench data (not the final experiment)

Collected on 2026-12-02 with `tests/netns_bench.sh` (Linux network namespaces,
same topology as our Mininet setup, HTB 10 Mbit + pfifo, TCP cubic), to test
the parser and plotting scripts on real logs.

* FIFO only: the kernel of the test machine had no fq_codel module, so the
  FQ-CoDel conditions must come from our Mininet VM.
* 3 repeats per condition (the real batch has 5).
* `raw/` = logs per trial, `results/trials.csv` = parser output,
  `results/plots/` = figures + summary.csv.
