# -*- coding: utf-8 -*-
"""容载比的解：错配一座站（2.34.0）

2.33.0 算出一个结论「6 座差 6.6MVA、7 座超 29MVA，两条路都跨不过 100 这一档」。
但它默认了「所有 110kV 站型相同」。放开这一条，解立刻出现：
6 座里把 1 座升到 2×63=126MVA，总容量 626MVA，容载比 1.96，落在 1.9~2.1 里。

代价是换 2 台主变（26MVA 增量），不动土建、不动间隔、不新增站址。

与两条旧路的对比：
  第 7 座（800MVA？不，7×100=700MVA）：+8,000 万，且 2.31.0 证明 12×5 无位置
  6 座各加第 3 台 50MVA（650MVA）：+1,800 万，r=2.04 合规但更贵
  6 座里 1 座升 2×63（626MVA）：+300~940 万，r=1.96 合规

主变单价两种口径：
  整体法：110kV 站 8,000 万 / 100MVA = 80 万元/MVA（含土建、间隔、二次）
  本体法：只换主变，约 12 万元/MVA
  升档只动主变，用本体法更准；整体法给出上界。
"""
from __future__ import annotations

STD = [100.0, 126.0, 150.0, 189.0, 200.0]   # 2×50 / 2×63 / 3×50 / 3×63 / 2×100
UNIT_LOW = 12.0                 # 万元/MVA，主变本体
UNIT_HIGH = 36.0                # 万元/MVA，主变占站造价 45% 的口径
LO, HI = 1.9, 2.1


def _load(city):
    """110kV 侧承担的负荷（220kV 直降时小于总负荷）"""
    return getattr(city, "load110", city.load)


def _base(city):
    """单站基础容量 = 主变台数 × 单台容量"""
    t = city.t110 if hasattr(city, "t110") else {}
    return t.get("n_per", 2) * t.get("mva", 50.0)


def _n(city):
    return getattr(city, "n110_built", None) or city.c.get("n110") or city.n110


def _need(city, n):
    L = _load(city)
    return L * LO, L * HI


def solve(city, n=None):
    """在 n 座前提下，求最小增量站型组合（只在 base 与 std 里挑）"""
    n = n or _n(city)
    lo, hi = _need(city, n)
    base = _base(city)
    best = None
    for k in range(0, n + 1):          # k 座升档
        for up in STD:
            if up <= base:
                continue
            tot = (n - k) * base + k * up
            if lo <= tot <= hi:
                gain = k * (up - base)
                if best is None or gain < best["gain"]:
                    best = {"n": n, "k": k, "up": up, "tot": tot,
                            "r": tot / _load(city), "gain": gain,
                            "cost_low": gain * UNIT_LOW, "cost_high": gain * UNIT_HIGH}
    return best


def feasible(city, n=None):
    """所有可行组合，按增量排序"""
    n = n or _n(city)
    lo, hi = _need(city, n)
    base = _base(city)
    out = []
    for k in range(0, n + 1):
        for up in STD:
            if up <= base:
                continue
            tot = (n - k) * base + k * up
            if lo <= tot <= hi:
                out.append({"n": n, "k": k, "up": up, "tot": tot,
                            "r": tot / _load(city), "gain": k * (up - base)})
    out.sort(key=lambda d: (d["gain"], d["k"]))
    return out


def options(city):
    """三条路摆在一起"""
    n = _n(city)
    base = _base(city)
    L = _load(city)
    out = [{"name": f"{n} 座全 {base:.0f}MVA", "tot": n * base,
            "r": n * base / L, "ok": LO <= n * base / L <= HI, "note": "现状"}]
    fs = feasible(city, n)
    for i, d in enumerate(fs[:2]):
        tag = "推荐" if i == 0 else "次优"
        out.append({"name": f"{n} 座中 {d['k']} 座升 {d['up']:.0f}MVA",
                    "tot": d["tot"], "r": d["r"],
                    "ok": LO <= d["r"] <= HI, "note": tag})
    tot = (n + 1) * base
    out.append({"name": f"{n + 1} 座全 {base:.0f}MVA", "tot": tot,
                "r": tot / L, "ok": LO <= tot / L <= HI, "note": "新增站址"})
    return out


def verify(city, tot):
    r = tot / city.load
    return {"tot": tot, "r": r, "ok": LO <= r <= HI,
            "over": max(0.0, r - HI), "under": max(0.0, LO - r)}


def summary(city, **kw):
    n = _n(city)
    base = _base(city)
    L = _load(city)
    best = solve(city, n)
    lo, hi = _need(city, n)
    st = getattr(city, "st_cost_110", 8000.0)
    return {"n": n, "need": (lo, hi), "base": n * base, "base_r": n * base / L,
            "best": best, "options": options(city),
            "r220": getattr(city, "cap220", 720.0) / city.load,
            "st_cost": st,
            "save_vs_7": (st - best["cost_high"]) if best else None}
