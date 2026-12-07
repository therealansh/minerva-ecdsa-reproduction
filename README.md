# Understanding and Reproducing Minerva: Recovering ECDSA Keys from Nonce Bit-Length Leakage

**Ansh Tyagi** — Stony Brook University — Cryptography (Prof. Omkant Pandey), Final Project, December 2026

Full report: [`report/report.pdf`](report/report.pdf)

> This is educational, variable-time code. Please do not use it for real keys.

## What is this project

The [Minerva paper](https://eprint.iacr.org/2020/728.pdf) showed that many smartcards and crypto libraries leak the **bit length** of the ECDSA nonce through signing time. This small leak is enough to recover a 256-bit private key from a few hundred to a few thousand signatures.

In this project I have implemented the full attack from scratch in Python:

- P-256 curve arithmetic and ECDSA signing/verification
- Converting leaky signatures into a Hidden Number Problem (HNP)
- Minerva's geometric bounds and recentering
- CVP-to-SVP lattice embedding
- Exact key check: a key is counted as recovered only if `candidate * G == public_key`

Only the LLL/BKZ lattice reduction is done by the [`fpylll`](https://github.com/fplll/fpylll) library. I wrote the code from the paper and the standards first. The authors' code was seen only afterwards, just to compare behaviour. No code was copied from it.

The leakage is simulated (Minerva's `sim` profile), so every experiment is exact and can be repeated with the same seeds.

## How the attack works (short version)

1. **ECDSA gives one equation per signature.** From `s = k⁻¹(z + r·x) mod n` we get `k ≡ t·x − u (mod n)` with `t = r/s` and `u = −z/s`. Here `t` and `u` are public and `x` is the private key. Every signature gives a new equation in the same unknown `x`.
2. **Timing leaks the nonce bit length.** If the scalar multiplication loop runs once per nonce bit, a fast signature means the nonce `k` has leading zero bits. So `0 ≤ k < n / 2^ℓ`.
3. **Geometric bounds.** Real timings are not exact bit lengths, so we only *rank* them. Out of `N` signatures, about `N / 2^ℓ` will have `ℓ` or more leading zeros. So the `j`-th fastest signature gets the bound `ℓ_j = floor(log2(N / j))`. We keep the `D` fastest signatures and drop bounds below 2 bits.
4. **Recentering.** Writing the bound as `|2^(ℓ+1)·k − n| < n` centres it at zero and gives one extra bit per signature. For `N = 1000, D = 90`, this raises the information from 389 to 479 bits.
5. **Lattice.** All the inequalities go into a `(D+2) × (D+2)` lattice basis. The secret key sits inside an unusually short vector. We run LLL, then progressive BKZ with block sizes 15, 20, 30, 40, 45, 48, 51, 53, 55 (same as Minerva §4.5). After every stage we check each row for the key.

## Setup

Tested on Apple Silicon (arm64), macOS, Python 3.14.0, `fpylll==0.6.4`, `cysignals==1.12.6`.

```bash
uv venv --python 3.14
source .venv/bin/activate
uv pip install -r requirements.txt
python -m unittest -v
```

(Plain `python -m venv .venv && pip install -r requirements.txt` also works if `fpylll` wheels are available for your machine.)

The tests check the [RFC 6979 P-256/SHA-256 test vector](https://datatracker.ietf.org/doc/html/rfc6979#appendix-A.2.5), the ECDSA-to-HNP identity, the lattice shape, tie ordering, and one small seeded 1,000-signature key recovery.

## Rerunning the experiments

To rerun everything in one go (takes a few hours):

```bash
bash run_experiments.sh
```

Or run each experiment one by one, as given below. All outputs go into `results/`. Every run has a cutoff (default 20 seconds); a run that times out is counted as a failure, it is not retried. Seeds are fixed so results are repeatable. Running more workers in parallel can make single runs slightly slower, so runs very close to the cutoff may change.

| # | Experiment | Command | Output | Approx. time |
|---|---|---|---|---|
| 0 | One key recovery | `python minerva_demo.py recover --seed 44 --signatures 1000` | printed JSON | ~10 s |
| 1 | Base experiment (N = 500/750/1000) | `python minerva_demo.py experiment --seeds 11,22,33,44,55 --max-seconds 20` | `trials.csv`, `summary.csv` | ~10 min |
| 2 | Noise tolerance | `python minerva_demo.py noise` | `noise_trials.csv`, `noise_summary.csv` | ~3 min |
| 3 | Noiseless N × D grid (800 runs) | `python minerva_demo.py grid` | `grid_trials.csv`, `grid_summary.csv` | ~40 min |
| 4 | Noisy grid (375 runs) | see below | `noisy_grid_*.csv` | ~20 min |
| 5 | 300 s cutoff at low N (100 runs) | see below | `grid_long_*.csv` | ~1–1.5 h |
| 6 | Authors' dataset cross-check | see below | printed JSON | ~5 s |
| 7 | Redraw all figures | `python analyze_results.py` | `results/*.svg` | seconds |

Noisy grid (experiment 4):

```bash
python minerva_demo.py grid --name noisy_grid --sigmas 0.895,1.215,1.354 \
  --signatures 1000,2000,3000,4000,6000 --dimensions 60,80,100,120,140 --recenter on
```

Longer cutoff (experiment 5):

```bash
python minerva_demo.py grid --name grid_long --signatures 500,750 --recenter on --max-seconds 300
```

Authors' dataset (experiment 6):

```bash
curl -L https://raw.githubusercontent.com/crocs-muni/minerva/master/data/data_sim.csv -o data_sim.csv
python minerva_demo.py artifact data_sim.csv --sample-seed 3 --skip 50 --signatures 1000
```

The loader checks the SHA-256 checksum (`a85784d3…248f7a`) and skips the first 50 rows, same as the authors' scripts. The true key in the file header is kept aside only for checking; the attack gets only the public key, signatures, hashes and timings.

Useful flags: `--workers` (parallel runs, default is half your CPU cores), `--max-seconds`, `--seeds`, `--dimension(s)`, `--signatures`, `--no-recenter`. Run `python minerva_demo.py <command> -h` for all options.

To rebuild the report PDF (needs `rsvg-convert` and `tectonic`):

```bash
python report/crop_figures.py
cd report && tectonic -X compile report.tex
```

## Experimental setup

- Each seed (11, 22, 33, 44, 55) makes a fresh key and fresh signatures. Smaller N uses the first part of the same list, so cells for one seed are nested.
- Leakage model from the proposal: `L = base + iter_time · B + noise`, where `B` is the nonce bit length and noise is Gaussian with std-dev σ. The attack only ranks timings, so `base` and `iter_time` do not matter, and σ is measured in nonce bits.
- Five seeds per cell, 20-second cutoff, runs in separate processes, 7–10 at a time on a 14-core Apple Silicon machine.

## Results

### 1. Validation against the authors' code

On the authors' released noiseless `data_sim.csv` (1,000 signatures, sample seed 3, D = 90), my implementation and the authors' proof-of-concept **both recover the same key at BKZ-15**, and both report 389 / 479 bits of information without / with recentering. My run took 1.57 s. See [`results/artifact_sim_1000.json`](results/artifact_sim_1000.json) and [`results/same_input_comparison.json`](results/same_input_comparison.json).

(The authors' side of this comparison was run with their own code, which is not part of this repo. Their 2020 code passes `BKZ.DEFAULT_STRATEGY`, which fails on the current `fpylll` wheel, so I removed only that argument to run it.)

### 2. Base experiment (D = 90, 5 seeds, 20 s cutoff)

| Signatures | Recentering | Keys recovered | Median runtime |
|---:|:---:|---:|---:|
| 500 | no | 0/5 | 20.0 s (cutoff) |
| 500 | yes | 0/5 | 20.0 s (cutoff) |
| 750 | no | 0/5 | 20.0 s (cutoff) |
| 750 | yes | 1/5 | 20.0 s (cutoff) |
| 1000 | no | 0/5 | 20.0 s (cutoff) |
| 1000 | yes | 3/5 | 5.7 s |

![Success by number of signatures](results/success_by_sample_count.svg)

### 3. Success rate vs number of signatures

Averaged over all ten dimensions (D = 50 to 140), from the 800-run noiseless grid:

- **With recentering**, the first key comes at N = 750. Success is 0.70 at 1,000, 0.94 at 1,250 and 1.0 by 2,000.
- **Without recentering**, nothing works below 1,500 signatures, and success is only 0.60 at 2,000.
- So recentering moves the 50% point from about 1,900 to about 900 signatures. It roughly halves the data needed, which is the same effect Minerva reports.

![Success vs N, this project and Minerva Fig. 9](results/success_vs_signatures_vs_paper.svg)

### 4. Lattice dimension × BKZ block size

N = 1,000, noiseless, recentering on. Progressive BKZ is deterministic, so one full run per (seed, D) tells us what would happen at every block-size cap. Hatched cells hit the cutoff before finishing that stage, so their result is unknown, not a failure.

![Keys recovered by dimension and BKZ block size](results/success_by_dimension_and_block_size.svg)

- **LLL alone never works.** BKZ-15 already recovers 1–3 of 5 keys at every D ≥ 60.
- **D = 50 is too small.** It has only 307 estimated bits against 357–664 for D ≥ 60. Four of five runs finished BKZ-48 or more without the key.
- **Bigger blocks add very little once D is enough.** Every success except one came at BKZ ≤ 30.
- **Seed 22 never recovers at any D.** Its 90 fastest nonces include 25 that are longer than the bound assumes, so no lattice setting can save it.

### 5. Noise tolerance (N = 1,000, D = 90, recentering on)

Same keys and nonces at every σ, only the noise changes. "Wrong bounds" is a ground-truth check that the attacker cannot see: how many of the 90 chosen nonces are longer than their assigned bound.

| σ (bits) | 0 | 0.1 | 0.2 | 0.3 | 0.4 | 0.5 | 0.75 | 1.0 |
|---|---|---|---|---|---|---|---|---|
| Keys recovered | 3/5 | 4/5 | 4/5 | 4/5 | 2/5 | 2/5 | 0/5 | 0/5 |
| Wrong bounds (median) | 2 | 2 | 2 | 4 | 7 | 9 | 26 | 36 |
| Median runtime (s) | 3.4 | 2.2 | 2.2 | 3.6 | 20† | 20† | 20† | 20† |

† cutoff reached by the median run.

![Noise tolerance at 1,000 signatures](results/noise_tolerance.svg)

- Up to σ ≈ 0.3 the noise only reshuffles nonces of the *same* bit length, so recovery is not affected. The extra success at σ = 0.1–0.3 is one seed (seed 11) picking a different set of 90 nonces. This is just sampling variation, it does not mean noise helps.
- From σ = 0.4 the wrong bounds go up fast and recovery falls. At σ = 0.75 nothing works (26 wrong bounds).
- The lattice can handle only a few wrong inequalities. So noisy timing needs more signatures: about 3,000 at σ = 0.895 and 4,000–6,000 at σ ≈ 1.2–1.35.

### 6. Comparison with Minerva

Minerva's evaluation is much bigger than mine (N from 500 to 10,000 in steps of 100, D from 50 to 140 in steps of 2, more than 18 core-years). So I use it only as a sanity check of trends, not as a target to match exactly. For the noisy runs, σ is set to the noise Minerva's Table 2 estimates for each real dataset (tpm 0.895, card 1.215, sw 1.354). Minerva's curves were read by eye from its Fig. 9 (about ±0.05).

![N × D heatmaps in Minerva Fig. 5 style](results/success_heatmaps_vs_paper.svg)

Smallest N with at least one verified recovery:

| Setting | Minerva (real data) | This project (simulated) |
|---|---:|---:|
| Noiseless, no recentering | 1,000 | 1,500 |
| Noiseless, recentering | 500 | 750 |
| tpm: real data vs Gaussian σ = 0.895 | 900 | 2,000 |
| card: real data vs Gaussian σ = 1.215 | 2,100 | 4,000 |
| sw: real data vs Gaussian σ = 1.354 | 1,200 | 4,000 |

My grid steps are 250–1,000 signatures (paper uses 100), so my values can overshoot by up to one step.

**Where I agree with the paper**

- Recentering shifts the whole curve left by a similar factor (paper's 50% points ≈ 660 and 1,400; mine ≈ 900 and 1,900).
- From about 1,250 signatures my recentered curve matches the paper: 0.94 / 0.96 / 1.0 at N = 1,250 / 1,500 / 2,000, against ≈ 0.91 / 0.96 / 1.0.
- Small dimensions need more signatures, same as the paper's Fig. 5.
- Gaussian noise at the tpm level follows the paper's real tpm curve closely (0.28 / 0.96 at N = 2,000 / 3,000, against ≈ 0.55 / 0.89).

**Where I differ**

- **Below about 1,000 signatures I need more data than the paper.** Every failure in the 20 s sweep was a timeout, mostly stuck inside BKZ-40. The paper ran the full schedule for "seconds to minutes".
- **A 300 s cutoff closes only part of the gap:**

  | N | 20 s cutoff | 300 s cutoff | Minerva Fig. 9 |
  |---:|---:|---:|---:|
  | 500 | 0/50 | 0/50 | ≈ 0.14 |
  | 750 | 9/50 (0.18) | 15/50 (0.30) | ≈ 0.61 |

  All new successes came at BKZ-40 after 105–117 s. For D ≥ 70 most runs were still inside BKZ-40 after 300 s. The likely reason is that the current `fpylll` release does not have the pruning strategies the authors' code loaded, so my BKZ uses full enumeration, which is much slower at block size 40 and above. I have not tested this.
- **A single Gaussian σ does not predict how hard the real datasets are.** My card-level noise is much easier than the real card data (0.44 vs ≈ 0.03 at N = 4,000), and my sw-level noise is much harder than real sw (0.12 vs ≈ 0.90). My interpretation (not tested): the attack uses only the fastest signatures, so what matters is the noise in that fast tail. A whole-dataset σ can overstate it (sw) or miss heavy outliers (card).

## Limitations

- All evidence is synthetic. No physical side channel was measured. The only real data used is the authors' noiseless simulated artifact.
- Five seeds per cell give trends, not exact probabilities.
- The Gaussian noise model is a simplification, as the card and sw comparison shows.
- The 20 s cutoff makes my low-N results conservative.
- Not done: the released device datasets, random subsets, and error correction.

## Conclusion

The reproduction confirms Minerva's main claim: leaking only the bit length of ECDSA nonces is enough to recover a P-256 private key from about a thousand signatures. My from-scratch code recovers keys from 750 noiseless signatures and gives exactly the same result as the authors' code on the same input. Recentering saves roughly half the signatures, a small BKZ block size is enough once the dimension is adequate, and noise above about 0.4 nonce bits must be paid for with more signatures.

The fix is simple: scalar multiplication must take the same time for every nonce, using a fixed number of loop iterations with complete addition formulas.

## Repository layout

```
minerva_demo.py        attack implementation + all experiment commands
test_minerva.py        unit tests
analyze_results.py     draws all figures from results/*.csv
run_experiments.sh     reruns every experiment
results/               saved CSV/JSON results and SVG figures
report/                report.tex, report.pdf, figures, crop_figures.py
```

## References

- J. Jančár, V. Sedláček, P. Švenda, M. Sýs. [Minerva: The curse of ECDSA nonces](https://eprint.iacr.org/2020/728.pdf). TCHES 2020(4).
- D. Boneh, R. Venkatesan. Hardness of computing the most significant bits of secret keys in Diffie–Hellman and related schemes. CRYPTO '96.
- P. Q. Nguyen, I. E. Shparlinski. The insecurity of ECDSA with partially known nonces. Designs, Codes and Cryptography, 2003.
- J. Renes, C. Costello, L. Batina. Complete addition formulas for prime order elliptic curves. EUROCRYPT 2016.
- [NIST FIPS 186-5](https://csrc.nist.gov/pubs/fips/186-5/final), [SP 800-186](https://csrc.nist.gov/pubs/sp/800/186/final), [RFC 6979](https://datatracker.ietf.org/doc/html/rfc6979).
- [fpylll](https://github.com/fplll/fpylll), [Minerva authors' repository](https://github.com/crocs-muni/minerva).
