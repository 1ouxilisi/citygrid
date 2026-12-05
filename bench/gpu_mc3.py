# -*- coding: utf-8 -*-
"""gpu_mc3 — 端到端对比：随机数生成、公式计算、分位统计全部在各自设备上完成。

不跨设备搬运数组，只取最终几个标量，所以比的是「同样的活，CPU 干多久、GPU 干多久」，
而不是「把 CPU 上的数组搬到 GPU 上算要多久」。每档先预热，排除 CUDA context 与内存池的首次开销。

用法（需 CUDA 版 torch）：
  python gpu_mc3.py                 # 默认 10 万 ~ 2000 万五档
  python gpu_mc3.py 100000 1000000  # 指定档位
"""
import sys
import time

import numpy as np


def cpu_path(n, seed=20261205):
    t0 = time.perf_counter()
    rng = np.random.default_rng(seed)
    g = np.clip(rng.normal(1.0, 0.08, n), 0.80, 1.30)
    u = np.clip(rng.normal(9400.0, 700.0, n), 7000.0, 12000.0)
    cap = rng.choice(np.array([360.0, 480.0, 720.0]), size=n, p=[0.25, 0.55, 0.20])
    n110 = np.clip(np.rint(rng.normal(43.0, 1.8, n)), 38, 48)
    mwf = rng.uniform(5.0, 7.0, n)

    L = 5719.0 * g
    r220 = 24.0 * cap / L
    r110 = n110 * 150.0 / (L * 0.60)
    p_hi = float((r220 > 2.0).mean())
    p_lo = float((r220 < 1.9).mean())
    p110 = float((r110 < 1.9).mean())
    q = np.percentile(r220, [10, 50, 90])
    return time.perf_counter() - t0, (p_hi, p_lo, p110, q[1])


def gpu_path(n, seed=20261205):
    import torch
    torch.manual_seed(seed)
    t0 = time.perf_counter()
    d = dict(device="cuda", dtype=torch.float64)
    g = (torch.randn(n, **d) * 0.08 + 1.0).clamp(0.80, 1.30)
    u = (torch.randn(n, **d) * 700.0 + 9400.0).clamp(7000.0, 12000.0)
    cap = torch.where(torch.rand(n, **d) < 0.25, 360.0,
                      torch.where(torch.rand(n, **d) < 0.55 / 0.75, 480.0, 720.0))
    n110 = (torch.randn(n, **d) * 1.8 + 43.0).round().clamp(38, 48)
    mwf = torch.rand(n, **d) * 2.0 + 5.0

    L = 5719.0 * g
    r220 = 24.0 * cap / L
    r110 = n110 * 150.0 / (L * 0.60)
    p_hi = float((r220 > 2.0).double().mean())
    p_lo = float((r220 < 1.9).double().mean())
    p110 = float((r110 < 1.9).double().mean())
    # torch.quantile 对超大张量有限制，改用排序取位
    sv, _ = torch.sort(r220)
    q = sv[(torch.tensor([0.1, 0.5, 0.9], **d) * (n - 1)).long()]
    torch.cuda.synchronize()
    return time.perf_counter() - t0, (p_hi, p_lo, p110, float(q[1]))


def main():
    sizes = [int(x) for x in sys.argv[1:]] or [100_000, 1_000_000, 5_000_000,
                                               10_000_000, 20_000_000]
    gpu_path(1000)      # 预热：建 context、分配内存池、编译 kernel
    cpu_path(1000)

    print(f"{'样本量':>12}{'CPU(s)':>10}{'GPU(s)':>10}{'加速':>8}"
          f"{'P(r220>2.0)':>13}{'r220 P50':>10}")
    for n in sizes:
        t_c, s_c = cpu_path(n)
        t_g, s_g = gpu_path(n)
        assert abs(s_c[0] - s_g[0]) < 0.02 and abs(s_c[3] - s_g[3]) < 0.01, (s_c, s_g)
        print(f"{n:>12,}{t_c:>10.3f}{t_g:>10.3f}{t_c/t_g:>7.1f}x"
              f"{s_c[0]*100:>12.2f}%{s_c[3]:>10.3f}")


if __name__ == "__main__":
    main()
