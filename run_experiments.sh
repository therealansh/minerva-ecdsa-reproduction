#!/usr/bin/env bash
# Reruns every experiment from the report, in order. Outputs go to results/.
# Full run takes a few hours on a laptop; run single steps from the README if you are short on time.
set -euo pipefail
cd "$(dirname "$0")"

python -m unittest -v

# 1. Single key recovery (sanity check)
python minerva_demo.py recover --seed 44 --signatures 1000

# 2. Base experiment: N = 500/750/1000, recentering off/on, D = 90
python minerva_demo.py experiment --seeds 11,22,33,44,55 --max-seconds 20

# 3. Noise tolerance at N = 1000
python minerva_demo.py noise

# 4. Noiseless N x D x recentering grid (800 runs)
python minerva_demo.py grid

# 5. Noisy grid at Minerva's Table 2 sigma values (375 runs)
python minerva_demo.py grid --name noisy_grid --sigmas 0.895,1.215,1.354 \
  --signatures 1000,2000,3000,4000,6000 --dimensions 60,80,100,120,140 --recenter on

# 6. Longer 300 s cutoff at low N (100 runs, slowest step)
python minerva_demo.py grid --name grid_long --signatures 500,750 --recenter on --max-seconds 300

# 7. Authors' released dataset cross-check
[ -f data_sim.csv ] || curl -L https://raw.githubusercontent.com/crocs-muni/minerva/master/data/data_sim.csv -o data_sim.csv
python minerva_demo.py artifact data_sim.csv --sample-seed 3 --skip 50 --signatures 1000

# 8. Redraw all figures
python analyze_results.py
