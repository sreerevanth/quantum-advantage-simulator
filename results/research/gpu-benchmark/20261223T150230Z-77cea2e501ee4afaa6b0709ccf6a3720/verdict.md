# CPU vs. CUDA Benchmark (Complex Autoregressive NQS)

- Cold CUDA warm-up (`n=2`, 10 steps): `30.894s`
- Precision: `float64/complex128` | CPU threads: `1` | Steps: `150`

## Enumerated NQS Training (CPU vs. CUDA)

| Qubits | Hidden | Seeds | CPU s (mean ± sd) | CUDA s (mean ± sd) | Speedup | Max |dE| | Min F(cpu,cuda) | Peak VRAM Alloc |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2 | 16 | 3 | 0.641 ± 0.572 | 1.157 ± 0.041 | 0.55x | 4.44e-16 | 1.000000 | 17.1 MB |
| 4 | 16 | 3 | 0.605 ± 0.090 | 1.909 ± 0.290 | 0.32x | 1.78e-15 | 1.000000 | 17.1 MB |
| 6 | 16 | 3 | 0.766 ± 0.031 | 2.119 ± 0.046 | 0.36x | 1.78e-15 | 1.000000 | 17.3 MB |
| 8 | 16 | 3 | 1.099 ± 0.010 | 2.858 ± 0.085 | 0.38x | 3.55e-15 | 1.000000 | 19.5 MB |
| 10 | 16 | 3 | 3.311 ± 0.424 | 5.018 ± 0.557 | 0.66x | 7.11e-15 | 1.000000 | 52.3 MB |
| 8 | 64 | 1 | 2.088 ± 0.000 | 3.479 ± 0.000 | 0.60x | 3.55e-15 | 1.000000 | 20.3 MB |
| 10 | 64 | 1 | 5.547 ± 0.000 | 4.400 ± 0.000 | 1.26x | 1.78e-15 | 1.000000 | 56.3 MB |
| 12 | 16 | 1 | 43.464 ± 0.000 | 13.695 ± 0.000 | 3.17x | 7.11e-15 | 1.000000 | 561.8 MB |

## Direct Ancestral Sampling (CPU vs. CUDA)

| Qubits | Shots | CPU s | CUDA s | CPU shots/s | CUDA shots/s | Speedup |
|---:|---:|---:|---:|---:|---:|---:|
| 6 | 10000 | 0.534 | 0.435 | 18730 | 23000 | 1.23x |
| 6 | 100000 | 0.101 | 0.185 | 990030 | 539428 | 0.54x |
| 6 | 500000 | 0.483 | 0.207 | 1035804 | 2419363 | 2.34x |
| 8 | 10000 | 0.008 | 0.004 | 1236930 | 2507753 | 2.03x |
| 8 | 100000 | 0.101 | 0.033 | 987679 | 3062146 | 3.10x |
| 8 | 500000 | 0.635 | 0.167 | 786803 | 2989990 | 3.80x |
| 10 | 10000 | 0.010 | 0.005 | 1015438 | 2101105 | 2.07x |
| 10 | 100000 | 0.127 | 0.040 | 785019 | 2503271 | 3.19x |
| 10 | 500000 | 0.716 | 0.208 | 697999 | 2407261 | 3.45x |

## Scope and limitations

Single-machine consumer laptop GPU benchmark (float64/complex128). Small dense training can be kernel-launch bound on GPU; values <1.0x indicate CPU was faster. This does not claim quantum advantage or general GPU speedup.
