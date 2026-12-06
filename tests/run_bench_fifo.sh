#!/usr/bin/env bash
# FIFO-only test batch on netns_bench (fq_codel is not available in this kernel).
# Same limits as the real batch; 3 repeats + an unloaded baseline. Run from the repo root.
OUT=${1:-data_bench/raw}
for rep in 1 2 3; do
  tests/netns_bench.sh "$OUT" baseline 100 $rep 30
  for L in 20 50 100 200 500; do tests/netns_bench.sh "$OUT" fifo $L $rep 30; done
done
