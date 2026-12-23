# Hardware and device execution

The original v0.1.0 release machine had CPU-only PyTorch, no CUDA device, no IBM token environment configuration and no saved IBM account. IBM experiments remain BLOCKED — IBM QUANTUM ACCESS REQUIRED. Simulator and mocked SDK paths are tested. No hardware result is fabricated.

## CUDA execution and measured RTX 3050 results

Complex NQS supports `cpu`, `cuda` and `auto`; explicit unavailable CUDA raises an actionable error. GPU use requires a CUDA-capable device and a matching PyTorch installation, then `qas suite --full --device cuda --seed 0`. Circuits and references remain CPU implementations; `artifacts.environment()` records GPU name, VRAM, CUDA version and compute capability, and `resources.MemorySampler(cuda=True)` synchronizes CUDA timers and records peak allocated/reserved VRAM for CUDA NQS jobs.

A post-v0.1.0 CUDA execution was performed on an **NVIDIA GeForce RTX 3050 Laptop GPU** (4 GB VRAM, compute capability 8.6, CUDA 12.6, PyTorch `2.14.1+cu126`, Windows 11, `float64/complex128`, `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`):

- **CUDA quick suite (21/21 jobs, verified)**: `results/research/research-quick/20261223T144202Z-109be863df7d4533b8179f4d507a38b6` (`64` SHA-256 verified files).
- **Controlled CPU vs. CUDA NQS benchmark (verified)**: `results/research/gpu-benchmark/20261223T150230Z-77cea2e501ee4afaa6b0709ccf6a3720` via `python scripts/gpu_benchmark.py --cpu-threads 1 --steps 150`.
  - Cold CUDA warm-up (`n=2`, 10 steps): `30.894s` (excluded from steady-state timings).
  - Enumerated training (`hidden=16`, 150 fixed steps, 3 seeds for `n<=10`): CPU was faster for small systems (`0.32x–0.66x` on CUDA for `n=2–10`). Crossover occurred at `n=10, hidden=64` (`1.26x`, `56.3 MB` peak VRAM) and `n=12, hidden=16` (`3.17x`, `43.464s` CPU vs `13.695s` CUDA, `561.8 MB` peak VRAM).
  - Numerical parity across all matched runs: max `|E_cpu - E_gpu| = 7.11e-15`, min `F(cpu, cuda) = 1.000000`.
  - Direct ancestral sampling reached up to `3.80x` speedup (`n=8`, 500k shots: `0.635s` CPU vs `0.167s` CUDA, `2.99M shots/s`) and `3.45x` at `n=10`, 500k shots.

These measurements characterize a single consumer laptop GPU in `float64/complex128` and do not establish quantum advantage or general GPU speedup across all workloads.

## IBM QPU adapter

Install `[hardware]`, configure a Qiskit Runtime account outside the repository, and run `qas hardware --backend BACKEND --shots 1000`. The command transpiles a Bell circuit, submits Runtime SamplerV2, and records backend, job ID, timestamp/provenance, transpiled depth/gates, exact probabilities and seeded simulator counts. Retrieval uses `qas hardware --backend BACKEND --shots 1000 --job-id ID`; pending jobs return a resumable command, completed jobs include hardware counts. Retrieval re-transpiles for diagnostic metadata and does not imply those new diagnostic counts are the original submitted ISA; retain the submission artifact as authoritative. Tokens are never printed or saved to artifacts.

[IBM Sampler documentation](https://quantum.cloud.ibm.com/docs/en/guides/get-started-with-sampler) describes service setup. Real service availability and backend permissions must be supplied externally.
