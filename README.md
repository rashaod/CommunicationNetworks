# Bufferbloat: FIFO vs CoDel vs FQ-CoDel (Group 10)

We measure how a large download delays other traffic on a 10 Mbps link,
using Mininet, tc, iperf3 and ping.

## Install (Ubuntu)
```
sudo apt install git mininet iperf3 tcpdump python3-pandas python3-matplotlib
git clone https://github.com/rashaod/CommunicationNetworks.git
cd CommunicationNetworks
```
Run all commands from this folder.

## Make the graphs again from our data
```
python3 code/analysis/parse_run2.py data/run2 -o results/run2/trials.csv
python3 code/analysis/plot_run2.py results/run2/trials.csv -o results/run2
python3 code/analysis/plot_run2_extra.py data/run2 results/run2/trials.csv -o results/run2
```

## Run one trial
```
sudo python3 code/run_trial.py --qdisc fq_codel --limit 500 --outdir data/test
```

## Run all experiments again (275 trials, about 5 hours)
Finished trials are skipped, so use a new output folder.
If it stops, run the same command to continue.
```
sudo python3 code/run_batch.py --exp E1,E2,E3,E4,E5,E6,base --outdir data/rerun
python3 code/analysis/parse_run2.py data/rerun -o results/rerun/trials.csv
python3 code/analysis/plot_run2.py results/rerun/trials.csv -o results/rerun
python3 code/analysis/plot_run2_extra.py data/rerun results/rerun/trials.csv -o results/rerun
```

## Folders
- `network.py`: topology and queues
- `short_flows.py`: short downloads
- `code/`: experiment and analysis scripts
- `data/run2/`: raw data used in the report
- `results/`: tables and figures
- `report/`: report sections
