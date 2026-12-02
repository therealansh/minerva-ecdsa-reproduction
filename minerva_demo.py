"""Educational, variable-time Minerva reproduction. Never use for real keys."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import multiprocessing as mp
import os
import random
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

from fpylll import BKZ, LLL, IntegerMatrix


# NIST P-256 / secp256r1 parameters (FIPS 186-5 and SP 800-186).
P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
A = P - 3
B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
GX = 0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296
GY = 0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
G = (GX, GY)
BETAS = (15, 20, 30, 40, 45, 48, 51, 53, 55)
OFFICIAL_SIM_SHA256 = "a85784d3be1b5f25424a479b0b59c1b48c71c290a218a2ee38956e6444248f7a"

Point = tuple[int, int] | None


class Sample(NamedTuple):
    """Only the values available to the simulated attacker."""

    z: int
    r: int
    s: int
    timing: float


def on_curve(point: Point) -> bool:
    return point is None or (point[1] * point[1] - point[0] ** 3 - A * point[0] - B) % P == 0


def point_add(left: Point, right: Point) -> Point:
    if left is None:
        return right
    if right is None:
        return left
    x1, y1 = left
    x2, y2 = right
    if x1 == x2 and (y1 + y2) % P == 0:
        return None
    slope = ((3 * x1 * x1 + A) * pow(2 * y1, -1, P)) % P if left == right else ((y2 - y1) * pow(x2 - x1, -1, P)) % P
    x3 = (slope * slope - x1 - x2) % P
    return x3, (slope * (x1 - x3) - y1) % P


def scalar_mult(scalar: int, point: Point = G) -> Point:
    scalar %= N
    result = None
    addend = point
    while scalar:
        if scalar & 1:
            result = point_add(result, addend)
        addend = point_add(addend, addend)
        scalar >>= 1
    return result


def digest(message: bytes) -> int:
    return int.from_bytes(hashlib.sha256(message).digest(), "big")


def sign_hash(z: int, private_key: int, nonce: int) -> tuple[int, int]:
    if not 1 <= private_key < N or not 1 <= nonce < N:
        raise ValueError("private key and nonce must lie in [1, n-1]")
    point = scalar_mult(nonce)
    if point is None or (r := point[0] % N) == 0:
        raise ValueError("ECDSA produced r=0; choose another nonce")
    s = (pow(nonce, -1, N) * (z + r * private_key)) % N
    if s == 0:
        raise ValueError("ECDSA produced s=0; choose another nonce")
    return r, s


def sign(message: bytes, private_key: int, nonce: int) -> tuple[int, int]:
    return sign_hash(digest(message), private_key, nonce)


def verify_hash(z: int, public_key: Point, signature: tuple[int, int]) -> bool:
    r, s = signature
    if public_key is None or not on_curve(public_key) or not (1 <= r < N and 1 <= s < N):
        return False
    inverse = pow(s, -1, N)
    point = point_add(scalar_mult(z * inverse), scalar_mult(r * inverse, public_key))
    return point is not None and point[0] % N == r


def verify(message: bytes, public_key: Point, signature: tuple[int, int]) -> bool:
    return verify_hash(digest(message), public_key, signature)


def generate_samples(count: int, seed: int) -> tuple[int, Point, list[Sample], list[int]]:
    """Generate exact bit-length leakage; Random is intentional for replay, not security."""
    rng = random.Random(seed)
    private_key = rng.randrange(1, N)
    public_key = scalar_mult(private_key)
    samples: list[Sample] = []
    nonces: list[int] = []
    while len(samples) < count:
        nonce = rng.randrange(1, N)
        z = digest(f"minerva-{seed}-{len(samples)}".encode())
        try:
            r, s = sign_hash(z, private_key, nonce)
        except ValueError:
            continue
        samples.append(Sample(z, r, s, nonce.bit_length()))
        nonces.append(nonce)
    return private_key, public_key, samples, nonces


def add_noise(samples: list[Sample], sigma: float, seed: int) -> list[Sample]:
    """Proposal model L = base + iter_time*B + noise, with sigma in units of iter_time.

    The attack only ranks timings, so base and iter_time cancel out; only sigma/iter_time matters.
    A separate RNG keeps keys and nonces identical across noise levels (paired comparison).
    """
    if not sigma:
        return samples
    rng = random.Random(f"noise-{seed}-{sigma}")
    return [sample._replace(timing=sample.timing + rng.gauss(0, sigma)) for sample in samples]


def bound_violations(samples: list[Sample], dimension: int, private_key: int) -> int:
    """Ground-truth diagnostic: selected nonces longer than the geometric bound assumes."""
    return sum(
        bits > 0 and ((private_key * t - u) % N).bit_length() > N.bit_length() - bits
        for t, u, bits in bounded_hnp(samples, dimension, recenter=False)
    )


def load_official_sim(path: Path) -> tuple[int, Point, list[Sample]]:
    """Read the authors' released noiseless dataset; keep its private key as ground truth only."""
    with path.open("rb") as binary:
        if hashlib.file_digest(binary, "sha256").hexdigest() != OFFICIAL_SIM_SHA256:
            raise ValueError("data_sim.csv SHA-256 does not match the authors' published checksum")
    with path.open() as handle:
        public_hex, message_hex, private_hex = handle.readline().split()
        if not public_hex.startswith("04") or len(public_hex) != 130:
            raise ValueError("expected an uncompressed P-256 public key")
        public_key = (int(public_hex[2:66], 16), int(public_hex[66:], 16))
        if not on_curve(public_key):
            raise ValueError("dataset public key is not on P-256")
        z = int.from_bytes(hashlib.sha1(bytes.fromhex(message_hex)).digest(), "big")
        samples = [Sample(z, int(r, 16), int(s, 16), int(timing)) for r, s, timing in csv.reader(handle)]
    if not samples or not verify_hash(z, public_key, (samples[0].r, samples[0].s)):
        raise ValueError("dataset signature does not verify as P-256/SHA-1")
    return int(private_hex, 16), public_key, samples


def hnp_values(sample: Sample) -> tuple[int, int]:
    inverse = pow(sample.s, -1, N)
    return sample.r * inverse % N, -sample.z * inverse % N


def bounded_hnp(samples: list[Sample], dimension: int, recenter: bool) -> list[tuple[int, int, int]]:
    if not 1 <= dimension <= len(samples):
        raise ValueError("dimension must lie between 1 and the sample count")
    total = len(samples)
    ranked = []
    for sample in samples:
        t, u = hnp_values(sample)
        ranked.append((sample.timing, sample.z, t, u))
    selected = sorted(ranked)[:dimension]
    hnp = []
    for rank, (_, _, t, u) in enumerate(selected, 1):
        bits = (total // rank).bit_length() - 1  # floor(log2(total/rank))
        bits = bits if bits >= 2 else 0
        if recenter:
            bits += 1
        hnp.append((t, u, bits))
    return hnp


def build_lattice(hnp: list[tuple[int, int, int]], recenter: bool = False) -> IntegerMatrix:
    """Minerva section 4.4 CVP-to-SVP embedding, with row-vector bases."""
    dimension = len(hnp)
    rows = [[0] * (dimension + 2) for _ in range(dimension + 2)]
    for index, (t, u, bits) in enumerate(hnp):
        scale = 1 << bits
        rows[index][index] = scale * N
        rows[dimension][index] = scale * t
        rows[dimension + 1][index] = scale * u + (N if recenter else 0)
    rows[dimension][dimension] = 1
    rows[dimension + 1][dimension + 1] = N
    return IntegerMatrix.from_matrix(rows)


def find_key(lattice: IntegerMatrix, public_key: Point) -> int | None:
    key_column = lattice.ncols - 2
    for row in range(lattice.nrows):
        value = int(lattice[row, key_column])
        for candidate in (value % N, (-value) % N):
            if candidate and scalar_mult(candidate) == public_key:
                return candidate
    return None


def recover(
    samples: list[Sample], public_key: Point, dimension: int = 90,
    recenter: bool = True, on_stage=None,
) -> dict:
    hnp = bounded_hnp(samples, dimension, recenter)
    lattice = build_lattice(hnp, recenter)
    started = time.perf_counter()
    LLL.reduction(lattice)
    key = find_key(lattice, public_key)
    reached: int | str = "LLL"
    if on_stage:
        on_stage(reached)
    for beta in BETAS:
        if key is not None:
            break
        reached = beta
        BKZ.reduction(lattice, BKZ.Param(block_size=beta, auto_abort=True))
        key = find_key(lattice, public_key)
        if on_stage:
            on_stage(reached)
    return {
        "success": key is not None,
        "key": f"0x{key:x}" if key is not None else "",
        "verified": key is not None and scalar_mult(key) == public_key,
        "samples": len(samples),
        "dimension": dimension,
        "lattice_dimension": lattice.nrows,
        "recenter": recenter,
        "estimated_bits": sum(bits for _, _, bits in hnp),
        "reached": reached,
        "last_stage": reached,
        "timed_out": False,
        "seconds": round(time.perf_counter() - started, 6),
    }


def _recover_worker(connection, samples, public_key, dimension, recenter):
    result = recover(samples, public_key, dimension, recenter,
                     on_stage=lambda stage: connection.send(("stage", stage)))
    connection.send(("done", result))
    connection.close()


def recover_with_timeout(
    samples: list[Sample], public_key: Point, dimension: int,
    recenter: bool, max_seconds: float,
) -> dict:
    receive, send = mp.get_context("spawn").Pipe(duplex=False)
    worker = mp.get_context("spawn").Process(
        target=_recover_worker,
        args=(send, samples, public_key, dimension, recenter),
    )
    worker.start()
    send.close()
    worker.join(max_seconds)
    timed_out = worker.is_alive()
    if timed_out:
        worker.terminate()
        worker.join()
    messages = []
    try:
        while receive.poll():
            messages.append(receive.recv())
    except EOFError:
        pass
    receive.close()
    done = [value for kind, value in messages if kind == "done"]
    if done:
        return done[0]
    if not timed_out:
        raise RuntimeError(f"recovery worker exited with code {worker.exitcode}")
    stages = [value for kind, value in messages if kind == "stage"]
    hnp = bounded_hnp(samples, dimension, recenter)
    return {
        "success": False, "key": "", "verified": False,
        "samples": len(samples), "dimension": dimension,
        "lattice_dimension": dimension + 2, "recenter": recenter,
        "estimated_bits": sum(bits for _, _, bits in hnp),
        "reached": "timeout", "last_stage": stages[-1] if stages else "",
        "timed_out": True, "seconds": max_seconds,
    }


def run_experiment(
    seeds: list[int], counts: tuple[int, ...], dimension: int,
    output: Path, max_seconds: float,
) -> list[dict]:
    output.mkdir(parents=True, exist_ok=True)
    trials = []
    columns = (
        "success", "key", "verified", "samples", "dimension",
        "lattice_dimension", "recenter", "estimated_bits", "reached",
        "last_stage", "timed_out", "seconds", "seed", "expected_key",
    )
    with (output / "trials.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, columns)
        writer.writeheader()
        for seed in seeds:
            private_key, public_key, all_samples, _ = generate_samples(max(counts), seed)
            for count in counts:
                for recenter in (True, False):
                    result = recover_with_timeout(all_samples[:count], public_key, dimension, recenter, max_seconds)
                    result.update(seed=seed, expected_key=f"0x{private_key:x}")
                    trials.append(result)
                    writer.writerow(result)
                    handle.flush()
                    print(json.dumps(result), flush=True)
    summaries = []
    for count in counts:
        for recenter in (False, True):
            group = [row for row in trials if row["samples"] == count and row["recenter"] == recenter]
            summaries.append({
                "samples": count,
                "recenter": recenter,
                "successes": sum(row["success"] for row in group),
                "trials": len(group),
                "median_seconds": statistics.median(row["seconds"] for row in group),
            })
    with (output / "summary.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, summaries[0])
        writer.writeheader()
        writer.writerows(summaries)
    return trials


STAGES = ("LLL", *BETAS)


def _write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, rows[0])
        writer.writeheader()
        writer.writerows(rows)


def _run_parallel(jobs: list[tuple], max_seconds: float, workers: int) -> list[dict]:
    """Each job is (extra columns, samples, public key, dimension, recenter); each trial is its own process."""
    def run(job):
        extra, samples, public_key, dimension, recenter = job
        result = recover_with_timeout(samples, public_key, dimension, recenter, max_seconds)
        result.update(extra)
        print(json.dumps(result), flush=True)
        return result
    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(run, jobs))


def run_noise_experiment(
    seeds: list[int], sigmas: list[float], count: int, dimension: int,
    output: Path, max_seconds: float, workers: int,
) -> list[dict]:
    """Same keys and nonces at every noise level; only the timing noise changes."""
    output.mkdir(parents=True, exist_ok=True)
    jobs = []
    for seed in seeds:
        private_key, public_key, samples, _ = generate_samples(count, seed)
        for sigma in sigmas:
            noisy = add_noise(samples, sigma, seed)
            extra = {
                "noise_sigma": sigma,
                "bound_violations": bound_violations(noisy, dimension, private_key),
                "seed": seed, "expected_key": f"0x{private_key:x}",
            }
            jobs.append((extra, noisy, public_key, dimension, True))
    trials = _run_parallel(jobs, max_seconds, workers)
    _write_csv(output / "noise_trials.csv", trials)
    summary = []
    for sigma in sigmas:
        group = [row for row in trials if row["noise_sigma"] == sigma]
        summary.append({
            "noise_sigma": sigma,
            "successes": sum(row["verified"] for row in group),
            "trials": len(group),
            "timeouts": sum(row["timed_out"] for row in group),
            "median_bound_violations": statistics.median(row["bound_violations"] for row in group),
            "median_seconds": statistics.median(row["seconds"] for row in group),
        })
    _write_csv(output / "noise_summary.csv", summary)
    return trials


def run_grid_experiment(
    seeds: list[int], counts: list[int], dimensions: list[int], recenters: list[bool],
    sigmas: list[float], output: Path, name: str, max_seconds: float, workers: int,
) -> list[dict]:
    """Paper-style sweep over N x D (x recentering x noise); one progressive run per cell and seed.

    Progressive BKZ is deterministic, so stopping at cap beta equals the prefix of the full run:
    a cap is solved if the key appeared at or before it, failed if that stage completed without
    the key, and unresolved if the time limit hit first. Smaller N is a prefix of the same signatures.
    """
    output.mkdir(parents=True, exist_ok=True)
    jobs = []
    for seed in seeds:
        private_key, public_key, samples, _ = generate_samples(max(counts), seed)
        for sigma in sigmas:
            noisy = add_noise(samples, sigma, seed)
            for count in counts:
                for dimension in dimensions:
                    for recenter in recenters:
                        extra = {"noise_sigma": sigma, "seed": seed, "expected_key": f"0x{private_key:x}"}
                        jobs.append((extra, noisy[:count], public_key, dimension, recenter))
    trials = _run_parallel(jobs, max_seconds, workers)
    _write_csv(output / f"{name}_trials.csv", trials)
    cells = []
    for sigma, count, dimension, recenter in sorted({
        (row["noise_sigma"], row["samples"], row["dimension"], row["recenter"]) for row in trials
    }):
        group = [row for row in trials if (row["noise_sigma"], row["samples"], row["dimension"],
                                           row["recenter"]) == (sigma, count, dimension, recenter)]
        for cap, stage in enumerate(STAGES):
            solved = sum(row["verified"] and STAGES.index(row["reached"]) <= cap for row in group)
            unresolved = sum(
                not (row["verified"] and STAGES.index(row["reached"]) <= cap)
                and (row["last_stage"] == "" or STAGES.index(row["last_stage"]) < cap)
                for row in group
            )
            cells.append({
                "noise_sigma": sigma, "samples": count, "recenter": recenter,
                "dimension": dimension, "block_size_cap": stage, "solved": solved,
                "failed": len(group) - solved - unresolved, "unresolved": unresolved,
                "trials": len(group),
            })
    _write_csv(output / f"{name}_summary.csv", cells)
    return trials


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("recover", help="run one seeded synthetic recovery")
    one.add_argument("--seed", type=int, default=44)
    one.add_argument("--signatures", type=int, default=1000)
    one.add_argument("--dimension", type=int, default=90)
    one.add_argument("--no-recenter", action="store_true")
    one.add_argument("--max-seconds", type=float, default=20)
    experiment = commands.add_parser("experiment", help="run the frozen N/recentering comparison")
    experiment.add_argument("--seeds", default="11,22,33,44,55")
    experiment.add_argument("--dimension", type=int, default=90)
    experiment.add_argument("--max-seconds", type=float, default=20)
    experiment.add_argument("--output", type=Path, default=Path("results"))
    noise = commands.add_parser("noise", help="success rate vs Gaussian timing noise")
    noise.add_argument("--seeds", default="11,22,33,44,55")
    noise.add_argument("--sigmas", default="0,0.1,0.2,0.3,0.4,0.5,0.75,1",
                       help="noise std-dev in units of one ladder iteration (one nonce bit)")
    noise.add_argument("--signatures", type=int, default=1000)
    noise.add_argument("--dimension", type=int, default=90)
    noise.add_argument("--max-seconds", type=float, default=20)
    noise.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    noise.add_argument("--output", type=Path, default=Path("results"))
    grid = commands.add_parser("grid", help="paper-style sweep over N, dimension and BKZ block size")
    grid.add_argument("--name", default="grid", help="output prefix: results/<name>_trials.csv, _summary.csv")
    grid.add_argument("--seeds", default="11,22,33,44,55")
    grid.add_argument("--dimensions", default="50,60,70,80,90,100,110,120,130,140")
    grid.add_argument("--signatures", default="500,750,1000,1250,1500,2000,2500,3000")
    grid.add_argument("--recenter", choices=("on", "off", "both"), default="both")
    grid.add_argument("--sigmas", default="0", help="timing noise std-dev in ladder iterations")
    grid.add_argument("--max-seconds", type=float, default=20)
    grid.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    grid.add_argument("--output", type=Path, default=Path("results"))
    artifact = commands.add_parser("artifact", help="attack the authors' released noiseless simulation data")
    artifact.add_argument("path", type=Path)
    artifact.add_argument("--sample-seed", type=int, default=1)
    artifact.add_argument("--skip", type=int, default=50)
    artifact.add_argument("--signatures", type=int, default=1000)
    artifact.add_argument("--dimension", type=int, default=90)
    artifact.add_argument("--no-recenter", action="store_true")
    artifact.add_argument("--max-seconds", type=float, default=20)
    args = parser.parse_args()
    if args.command == "recover":
        private_key, public_key, samples, _ = generate_samples(args.signatures, args.seed)
        result = recover_with_timeout(samples, public_key, args.dimension, not args.no_recenter, args.max_seconds)
        result["expected_key"] = f"0x{private_key:x}"
        print(json.dumps(result, indent=2))
    elif args.command == "experiment":
        run_experiment(
            [int(seed) for seed in args.seeds.split(",")],
            (500, 750, 1000), args.dimension, args.output, args.max_seconds,
        )
    elif args.command == "noise":
        run_noise_experiment(
            [int(seed) for seed in args.seeds.split(",")],
            [float(sigma) for sigma in args.sigmas.split(",")],
            args.signatures, args.dimension, args.output, args.max_seconds, args.workers,
        )
    elif args.command == "grid":
        run_grid_experiment(
            [int(seed) for seed in args.seeds.split(",")],
            [int(count) for count in args.signatures.split(",")],
            [int(dimension) for dimension in args.dimensions.split(",")],
            {"on": [True], "off": [False], "both": [False, True]}[args.recenter],
            [float(sigma) for sigma in args.sigmas.split(",")],
            args.output, args.name, args.max_seconds, args.workers,
        )
    else:
        private_key, public_key, samples = load_official_sim(args.path)
        eligible = samples[args.skip:]
        if args.signatures > len(eligible):
            parser.error("--signatures exceeds the dataset remaining after --skip")
        chosen = random.Random(args.sample_seed).sample(eligible, args.signatures)
        result = recover_with_timeout(
            chosen, public_key, args.dimension, not args.no_recenter, args.max_seconds,
        )
        result.update(
            sample_seed=args.sample_seed, skipped=args.skip,
            dataset_sha256=OFFICIAL_SIM_SHA256,
            expected_key=f"0x{private_key:x}",
        )
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
