"""Reproducible CPU vs. CUDA benchmark for QAS complex autoregressive NQS.

Compares exact-energy training (float64/complex128) and direct ancestral sampling
across CPU and CUDA with explicit warm-up separation, synchronized CUDA timers,
peak VRAM tracking, numerical parity checks, and SHA-256 sealed artifacts.
"""

from __future__ import annotations

import argparse
import csv
import math
import statistics
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import torch

from qas import artifacts, autoregressive, exact, metrics
from qas.integrity import atomic_json, seal
from qas.resources import MemorySampler, sync_cuda


def _mean_sd(values: list[float]) -> tuple[float, float]:
    if not values:
        return (math.nan, math.nan)
    if len(values) == 1:
        return (float(values[0]), 0.0)
    return (float(statistics.mean(values)), float(statistics.stdev(values)))


def _run_train_once(
    matrix: np.ndarray,
    ground: np.ndarray,
    n: int,
    hidden: int,
    steps: int,
    seed: int,
    device: str,
) -> tuple[dict, np.ndarray]:
    use_cuda = device.startswith("cuda")
    with MemorySampler(cuda=use_cuda) as mem:
        sync_cuda(device)
        start = time.perf_counter()
        result = autoregressive.train(
            matrix,
            n,
            seed=seed,
            steps=steps,
            hidden=hidden,
            optimizer="Adam",
            device=device,
            tolerance=0.0,  # fixed step count for fair timing comparisons
            patience=max(2, steps + 1),
        )
        sync_cuda(device)
        elapsed = time.perf_counter() - start
    state = result["state"]
    cmp = metrics.compare(state, ground, matrix, n)
    row = {
        "workload": "train",
        "qubits": n,
        "hidden": hidden,
        "steps": steps,
        "seed": seed,
        "device": device,
        "wall_seconds": elapsed,
        "iterations": result["iterations"],
        "parameter_count": result["parameter_count"],
        "hamiltonian_bytes": int(matrix.nbytes),
        "state_bytes": int(ground.nbytes),
        "energy": float(cmp["energy"]),
        "absolute_energy_error": float(cmp["absolute_energy_error"]),
        "fidelity": float(cmp["fidelity"]),
        "peak_rss_bytes": int(mem.peak),
        "cuda_peak_allocated_bytes": mem.cuda_peak_allocated,
        "cuda_peak_reserved_bytes": mem.cuda_peak_reserved,
    }
    return row, state


def _run_sample_once(
    n: int,
    hidden: int,
    shots: int,
    seed: int,
    device: str,
) -> dict:
    use_cuda = device.startswith("cuda")
    model = autoregressive.Autoregressive(n=n, hidden=hidden, seed=seed, device=device)
    with MemorySampler(cuda=use_cuda) as mem:
        sync_cuda(device)
        start = time.perf_counter()
        _ = model.sample(shots, seed=seed)
        sync_cuda(device)
        elapsed = time.perf_counter() - start
    return {
        "workload": "sample",
        "qubits": n,
        "hidden": hidden,
        "shots": shots,
        "seed": seed,
        "device": device,
        "wall_seconds": elapsed,
        "samples_per_second": float(shots / elapsed) if elapsed > 0 else math.nan,
        "peak_rss_bytes": int(mem.peak),
        "cuda_peak_allocated_bytes": mem.cuda_peak_allocated,
        "cuda_peak_reserved_bytes": mem.cuda_peak_reserved,
    }


def _plot(directory: Path, train_summary: list[dict], sample_summary: list[dict]) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.4))

    # Panel 1: Training wall time (hidden=16) CPU vs CUDA
    ax = axes[0]
    h16 = sorted((r for r in train_summary if r["hidden"] == 16), key=lambda r: r["qubits"])
    if h16:
        qs = [r["qubits"] for r in h16]
        cpu_m = [r["cpu_seconds_mean"] for r in h16]
        gpu_m = [r["cuda_seconds_mean"] for r in h16]
        ax.plot(qs, cpu_m, marker="o", linewidth=2, label="CPU (float64/complex128)", color="#52616b")
        ax.plot(qs, gpu_m, marker="s", linewidth=2, label="CUDA (float64/complex128)", color="#17685f")
        ax.set_yscale("log")
        ax.set_xticks(qs)
        ax.set_xlabel("Qubits (n)")
        ax.set_ylabel("Training wall time (s, log scale)")
        ax.set_title("Enumerated NQS training (hidden=16, 150 steps)")
        ax.grid(True, alpha=0.3)
        ax.legend(fontsize=8.5)
        for r in h16:
            sp = r["speedup_cpu_over_cuda"]
            if np.isfinite(sp):
                y = min(r["cpu_seconds_mean"], r["cuda_seconds_mean"])
                ax.annotate(
                    f"{sp:.2f}x",
                    (r["qubits"], y),
                    textcoords="offset points",
                    xytext=(0, -14),
                    ha="center",
                    fontsize=7.5,
                    color="#1f2933",
                )

    # Panel 2: Direct sampling speedup across shots
    ax = axes[1]
    for n in sorted({r["qubits"] for r in sample_summary}):
        sub = sorted((r for r in sample_summary if r["qubits"] == n), key=lambda r: r["shots"])
        ax.plot(
            [r["shots"] for r in sub],
            [r["speedup_cpu_over_cuda"] for r in sub],
            marker="o",
            linewidth=2,
            label=f"n={n}",
        )
    ax.axhline(1.0, color="#666666", linestyle="--", linewidth=1, label="Parity (1.0x)")
    ax.set_xscale("log")
    ax.set_xlabel("Direct ancestral shots")
    ax.set_ylabel("Speedup (CPU time / CUDA time)")
    ax.set_title("Autoregressive direct sampling speedup")
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=8.5)

    fig.tight_layout()
    fig.savefig(directory / "figures" / "cpu-vs-gpu-benchmark.png", dpi=180)
    fig.savefig(directory / "figures" / "cpu-vs-gpu-benchmark.pdf")
    plt.close(fig)


def run(
    output: str = "results/research",
    cpu_threads: int = 1,
    steps: int = 150,
    seeds: list[int] | None = None,
    qubits: list[int] | None = None,
    sample_qubits: list[int] | None = None,
    sample_shots: list[int] | None = None,
    include_wide: bool = True,
    include_n12: bool = True,
) -> Path:
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA hardware/runtime unavailable")
    torch.set_num_threads(cpu_threads)

    seeds = seeds or [0, 1, 2]
    qubits = qubits or [2, 4, 6, 8, 10]
    sample_qubits = sample_qubits or [6, 8, 10]
    sample_shots = sample_shots or [10_000, 100_000, 500_000]

    train_cases: list[tuple[int, int, list[int]]] = [(n, 16, seeds) for n in qubits]
    if include_wide:
        train_cases.append((8, 64, [seeds[0]]))
        train_cases.append((10, 64, [seeds[0]]))
    if include_n12:
        train_cases.append((12, 16, [seeds[0]]))

    config = {
        "experiment_id": "gpu-benchmark",
        "kind": "cpu-vs-cuda-benchmark",
        "precision": "float64/complex128",
        "cpu_threads": cpu_threads,
        "steps": steps,
        "seeds": seeds,
        "train_cases": [
            {"qubits": n, "hidden": h, "seeds": s} for n, h, s in train_cases
        ],
        "sample_qubits": sample_qubits,
        "sample_shots": sample_shots,
        "notes": [
            "Fixed step count (no early stopping) for fair timing parity",
            "Explicit torch.cuda.synchronize() around every timed section",
            "Warm-up run recorded separately and excluded from steady-state means",
            "Single-machine consumer laptop RTX 3050 (4 GB VRAM); no general advantage claim",
        ],
    }
    directory = artifacts.create(output, config)
    print(f"Benchmark output: {directory}", flush=True)

    # Separate cold CUDA warm-up measurement
    ref_mat_w = exact.hamiltonian(2, model="tfim", h=1.0)
    ref_gs_w = exact.solve(ref_mat_w)[1][:, 0]
    warmup_row, _ = _run_train_once(ref_mat_w, ref_gs_w, 2, 16, 10, 999, "cuda")
    print(f"Cold CUDA warmup (n=2, 10 steps): {warmup_row['wall_seconds']:.3f}s", flush=True)

    # Also warm up sampling path
    _ = _run_sample_once(2, 16, 1000, 999, "cuda")

    rows: list[dict] = []
    parity_rows: list[dict] = []
    train_summary: list[dict] = []
    ref_cache: dict[int, tuple[np.ndarray, np.ndarray]] = {}

    for n, hidden, case_seeds in train_cases:
        if n not in ref_cache:
            t0 = time.perf_counter()
            mat = exact.hamiltonian(n, model="tfim", h=1.0)
            gs = exact.solve(mat)[1][:, 0]
            ref_time = time.perf_counter() - t0
            ref_cache[n] = (mat, gs)
            print(f"Reference TFIM n={n} built & diagonalized in {ref_time:.3f}s ({mat.nbytes / 1e6:.2f} MB)", flush=True)
        mat, gs = ref_cache[n]

        cpu_times, gpu_times = [], []
        cpu_errs, gpu_errs = [], []
        gpu_allocs, gpu_reserves = [], []
        energy_diffs, state_overlaps = [], []

        for s in case_seeds:
            r_cpu, psi_cpu = _run_train_once(mat, gs, n, hidden, steps, s, "cpu")
            r_gpu, psi_gpu = _run_train_once(mat, gs, n, hidden, steps, s, "cuda")
            rows.extend([r_cpu, r_gpu])
            cpu_times.append(r_cpu["wall_seconds"])
            gpu_times.append(r_gpu["wall_seconds"])
            cpu_errs.append(r_cpu["absolute_energy_error"])
            gpu_errs.append(r_gpu["absolute_energy_error"])
            gpu_allocs.append(r_gpu["cuda_peak_allocated_bytes"])
            gpu_reserves.append(r_gpu["cuda_peak_reserved_bytes"])
            e_diff = abs(r_cpu["energy"] - r_gpu["energy"])
            overlap = float(abs(np.vdot(psi_cpu, psi_gpu)) ** 2)
            energy_diffs.append(e_diff)
            state_overlaps.append(overlap)
            parity_rows.append(
                {
                    "qubits": n,
                    "hidden": hidden,
                    "seed": s,
                    "cpu_seconds": r_cpu["wall_seconds"],
                    "cuda_seconds": r_gpu["wall_seconds"],
                    "speedup": r_cpu["wall_seconds"] / r_gpu["wall_seconds"],
                    "abs_energy_diff_cpu_cuda": e_diff,
                    "cpu_cuda_state_fidelity": overlap,
                }
            )
            print(
                f"[train] n={n:2d} h={hidden:2d} seed={s} | "
                f"cpu={r_cpu['wall_seconds']:.3f}s cuda={r_gpu['wall_seconds']:.3f}s "
                f"speedup={r_cpu['wall_seconds'] / r_gpu['wall_seconds']:.2f}x | "
                f"|dE|={e_diff:.2e} vram={r_gpu['cuda_peak_allocated_bytes'] / 1e6:.1f}MB",
                flush=True,
            )

        c_m, c_sd = _mean_sd(cpu_times)
        g_m, g_sd = _mean_sd(gpu_times)
        train_summary.append(
            {
                "qubits": n,
                "hidden": hidden,
                "n_seeds": len(case_seeds),
                "cpu_seconds_mean": c_m,
                "cpu_seconds_sd": c_sd,
                "cuda_seconds_mean": g_m,
                "cuda_seconds_sd": g_sd,
                "speedup_cpu_over_cuda": c_m / g_m if g_m > 0 else math.nan,
                "cpu_energy_err_mean": _mean_sd(cpu_errs)[0],
                "cuda_energy_err_mean": _mean_sd(gpu_errs)[0],
                "max_abs_energy_diff_cpu_cuda": max(energy_diffs),
                "min_cpu_cuda_state_fidelity": min(state_overlaps),
                "cuda_peak_allocated_bytes_max": int(max(gpu_allocs)),
                "cuda_peak_reserved_bytes_max": int(max(gpu_reserves)),
                "hamiltonian_bytes": int(mat.nbytes),
            }
        )

    # Direct ancestral sampling benchmark
    sample_summary: list[dict] = []
    for n in sample_qubits:
        for shots in sample_shots:
            cpu_times, gpu_times = [], []
            for s in seeds:
                r_cpu = _run_sample_once(n, 16, shots, s, "cpu")
                r_gpu = _run_sample_once(n, 16, shots, s, "cuda")
                rows.extend([r_cpu, r_gpu])
                cpu_times.append(r_cpu["wall_seconds"])
                gpu_times.append(r_gpu["wall_seconds"])
            c_m, c_sd = _mean_sd(cpu_times)
            g_m, g_sd = _mean_sd(gpu_times)
            sp = c_m / g_m if g_m > 0 else math.nan
            sample_summary.append(
                {
                    "qubits": n,
                    "hidden": 16,
                    "shots": shots,
                    "n_seeds": len(seeds),
                    "cpu_seconds_mean": c_m,
                    "cpu_seconds_sd": c_sd,
                    "cuda_seconds_mean": g_m,
                    "cuda_seconds_sd": g_sd,
                    "cpu_samples_per_sec": shots / c_m if c_m > 0 else math.nan,
                    "cuda_samples_per_sec": shots / g_m if g_m > 0 else math.nan,
                    "speedup_cpu_over_cuda": sp,
                }
            )
            print(
                f"[sample] n={n:2d} shots={shots:6d} | "
                f"cpu={c_m:.3f}s cuda={g_m:.3f}s speedup={sp:.2f}x",
                flush=True,
            )

    _plot(directory, train_summary, sample_summary)

    # Save CSV, JSON, and markdown summary report
    keys = sorted({k for r in rows for k in r})
    with (directory / "summary.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)

    atomic_json(
        directory / "metrics.json",
        {
            "complete": True,
            "verdict": "BENCHMARKED",
            "warmup": warmup_row,
            "train_summary": train_summary,
            "parity": parity_rows,
            "sample_summary": sample_summary,
            "rows": rows,
        },
    )

    lines = [
        "# CPU vs. CUDA Benchmark (Complex Autoregressive NQS)",
        "",
        f"- Cold CUDA warm-up (`n=2`, 10 steps): `{warmup_row['wall_seconds']:.3f}s`",
        f"- Precision: `float64/complex128` | CPU threads: `{cpu_threads}` | Steps: `{steps}`",
        "",
        "## Enumerated NQS Training (CPU vs. CUDA)",
        "",
        "| Qubits | Hidden | Seeds | CPU s (mean ± sd) | CUDA s (mean ± sd) | Speedup | Max |dE| | Min F(cpu,cuda) | Peak VRAM Alloc |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in train_summary:
        lines.append(
            f"| {r['qubits']} | {r['hidden']} | {r['n_seeds']} "
            f"| {r['cpu_seconds_mean']:.3f} ± {r['cpu_seconds_sd']:.3f} "
            f"| {r['cuda_seconds_mean']:.3f} ± {r['cuda_seconds_sd']:.3f} "
            f"| {r['speedup_cpu_over_cuda']:.2f}x "
            f"| {r['max_abs_energy_diff_cpu_cuda']:.2e} "
            f"| {r['min_cpu_cuda_state_fidelity']:.6f} "
            f"| {r['cuda_peak_allocated_bytes_max'] / 1e6:.1f} MB |"
        )
    lines.extend(
        [
            "",
            "## Direct Ancestral Sampling (CPU vs. CUDA)",
            "",
            "| Qubits | Shots | CPU s | CUDA s | CPU shots/s | CUDA shots/s | Speedup |",
            "|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for r in sample_summary:
        lines.append(
            f"| {r['qubits']} | {r['shots']} "
            f"| {r['cpu_seconds_mean']:.3f} "
            f"| {r['cuda_seconds_mean']:.3f} "
            f"| {r['cpu_samples_per_sec']:.0f} "
            f"| {r['cuda_samples_per_sec']:.0f} "
            f"| {r['speedup_cpu_over_cuda']:.2f}x |"
        )
    lines.extend(
        [
            "",
            "## Scope and limitations",
            "",
            "Single-machine consumer laptop GPU benchmark (float64/complex128). "
            "Small dense training can be kernel-launch bound on GPU; values <1.0x indicate CPU was faster. "
            "This does not claim quantum advantage or general GPU speedup.",
            "",
        ]
    )
    report = "\n".join(lines)
    (directory / "verdict.md").write_text(report, encoding="utf-8")
    seal(directory)
    print("\n" + report, flush=True)
    return directory


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="results/research")
    parser.add_argument("--cpu-threads", type=int, default=1)
    parser.add_argument("--steps", type=int, default=150)
    parser.add_argument("--no-wide", action="store_true")
    parser.add_argument("--no-n12", action="store_true")
    args = parser.parse_args()
    print(
        run(
            output=args.output,
            cpu_threads=args.cpu_threads,
            steps=args.steps,
            include_wide=not args.no_wide,
            include_n12=not args.no_n12,
        )
    )


if __name__ == "__main__":
    main()
