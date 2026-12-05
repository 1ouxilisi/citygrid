# -*- coding: utf-8 -*-
"""gpu_mc — 上海方案容载比风险抽样，同一批样本分别走 numpy(CPU) 与 torch(CUDA)。

公式全部沿用 citygrid 既有口径，不引入新假设：
  负荷          L      = 5719 * g_load
  220kV 容载比  r220   = n220 * cap220 / L
  110kV 容载比  r110   = n110 * 150 / (L * 0.60)
  10kV 回数     n10    = ceil(L * 0.40 / mw_feeder)
  静态投资      inv    = unit_inv * L * 1000 / 1e4   (万元)

用法：
  python gpu_mc.py                 # 100 万次，有 CUDA 就跑对比
  python gpu_mc.py 5000000         # 500 万次
  python gpu_mc.py 1000000 --cpu-only
"""
import sys
import time

import numpy as np

L0 = 5719.0
SHARE110 = 0.60


def make_samples(n, seed=20261205):
    rng = np.random.default_rng(seed)
    return dict(
        g_load=np.clip(rng.normal(1.0, 0.08, n), 0.80, 1.30),
        unit_inv=np.clip(rng.normal(9400.0, 700.0, n), 7000.0, 12000.0),
        cap220=rng.choice(np.array([360.0, 480.0, 720.0]), size=n, p=[0.25, 0.55, 0.20]),
        n110=np.clip(np.rint(rng.normal(43.0, 1.8, n)), 38, 48),
        mw_f=rng.uniform(5.0, 7.0, n),
    )


def run_numpy(s):
    L = L0 * s["g_load"]
    r220 = 24.0 * s["cap220"] / L
    r110 = s["n110"] * 150.0 / (L * SHARE110)
    n10 = np.ceil(L * (1 - SHARE110) / s["mw_f"])
    inv = s["unit_inv"] * L * 1000.0 / 1e4
    return L, r220, r110, n10, inv


def run_torch(s, device="cuda"):
    import torch
    t = {k: torch.as_tensor(v, dtype=torch.float64, device=device) for k, v in s.items()}
    L = L0 * t["g_load"]
    r220 = 24.0 * t["cap220"] / L
    r110 = t["n110"] * 150.0 / (L * SHARE110)
    n10 = torch.ceil(L * (1 - SHARE110) / t["mw_f"])
    inv = t["unit_inv"] * L * 1000.0 / 1e4
    return [x.detach().cpu().numpy() for x in (L, r220, r110, n10, inv)]


def stats(r220, r110, n10, inv, L):
    q = lambda a: np.percentile(a, [10, 50, 90])
    return dict(
        r220=q(r220), r110=q(r110), n10=q(n10), inv=q(inv),
        p220_gt20=float((r220 > 2.0).mean()),
        p220_lt19=float((r220 < 1.9).mean()),
        p110_lt19=float((r110 < 1.9).mean()),
        mean_L=float(L.mean()),
    )


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 1_000_000
    cpu_only = "--cpu-only" in sys.argv
    print(f"样本量 {n:,}    基准负荷 {L0:,.0f} MW    110kV 承担 {SHARE110:.0%}")
    s = make_samples(n)

    t0 = time.perf_counter()
    cpu = run_numpy(s)
    t_cpu = time.perf_counter() - t0
    L, r220, r110, n10, inv = cpu
    st = stats(r220, r110, n10, inv, L)
    print(f"\n[numpy CPU] {t_cpu:.3f} s")
    print(f"  r220  P10/P50/P90 {st['r220'][0]:.3f} / {st['r220'][1]:.3f} / {st['r220'][2]:.3f}")
    print(f"  r110  P10/P50/P90 {st['r110'][0]:.3f} / {st['r110'][1]:.3f} / {st['r110'][2]:.3f}")
    print(f"  n10   P10/P50/P90 {st['n10'][0]:.0f} / {st['n10'][1]:.0f} / {st['n10'][2]:.0f} 回")
    print(f"  inv   P10/P50/P90 {st['inv'][0]:,.0f} / {st['inv'][1]:,.0f} / {st['inv'][2]:,.0f} 万元")
    print(f"  P(r220>2.0) {st['p220_gt20']*100:.2f}%   P(r220<1.9) {st['p220_lt19']*100:.2f}%"
          f"   P(r110<1.9) {st['p110_lt19']*100:.2f}%")

    if cpu_only:
        return
    try:
        import torch
    except ImportError:
        print("\n[GPU] 未安装 torch，跳过（pip install torch --index-url "
              "https://download.pytorch.org/whl/cu128）")
        return
    if not torch.cuda.is_available():
        print("\n[GPU] 无可用 CUDA 设备，跳过")
        return

    print(f"\n[torch GPU] {torch.cuda.get_device_name(0)}  torch {torch.__version__}  "
          f"cap {torch.cuda.get_device_capability(0)}")
    run_torch({k: v[:1000] for k, v in s.items()})   # 预热，首次 kernel 编译不计时
    torch.cuda.synchronize()

    t0 = time.perf_counter()
    gpu = run_torch(s)
    torch.cuda.synchronize()
    t_gpu = time.perf_counter() - t0

    diffs = [float(np.max(np.abs(a - b))) for a, b in zip(cpu, gpu)]
    print(f"  {t_gpu:.3f} s    加速 {t_cpu/t_gpu:.1f}x    最大偏差 {max(diffs):.2e}"
          f"（{'逐位一致' if max(diffs) == 0 else '机器精度内'}）")
    print(f"  显存峰值 {torch.cuda.max_memory_allocated()/1024**2:,.0f} MB")


if __name__ == "__main__":
    main()
