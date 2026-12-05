# -*- coding: utf-8 -*-
"""度电成本的敏感性排序（2.22.0）

21 个版本里做过很多单点敏感性（站型、电价、可靠性、分期），但没人回答过一个问题：
这九个假设里，哪个松一格最要命？

本模块把九个参数各推两个方向，看度电成本动多少，按跨度排序——这就是龙卷风图。
基准口径取最新的爬坡 + 分时电价（0.1437 元/kWh）。
"""
from __future__ import annotations

import copy

from . import lcc as _lcc
from . import tariff as _tariff

# (名称, 取值范围说明「低成本侧 / 高成本侧」, 侧 A kwargs, 侧 B kwargs)
# 说明里的顺序与 A/B 严格对应：A 恒为成本较低的取值，B 恒为成本较高的取值。
CASES = [
    ("静态投资", "±10%", {"inv_scale": 0.90}, {"inv_scale": 1.10}),
    ("达产节奏", "提前 2 年 / 推后 2 年", {"shift": 2}, {"shift": -2}),
    ("上网电价", "0.50 / 0.90 元/kWh", {"price_scale": 0.50 / 0.60}, {"price_scale": 0.90 / 0.60}),
    ("折现率", "8% / 4%", {"rate": 0.08}, {"rate": 0.04}),
    ("线损率", "4.5% / 6.5%", {"loss_rate": 0.045}, {"loss_rate": 0.065}),
    ("建设期利息", "0 / 8%", {"build_rate": 0.0}, {"build_rate": 0.08}),
    ("运维费率", "1.5% / 2.2%", {"om_rate": 0.015}, {"om_rate": 0.022}),
    ("产电比", "8 / 70 元/kWh", {"voell": 8}, {"voell": 70}),
    ("残值率", "8% / 2%", {"resid_rate": 0.08}, {"resid_rate": 0.02}),
]


def _unit(city, loss_price, shift=0, inv_scale=1.0, price_scale=1.0, **kw):
    c = copy.copy(city)
    if inv_scale != 1.0:
        c.inv = city.inv * inv_scale
    prof = {y - shift: v for y, v in _lcc.PROFILE.items()} if shift else None
    kw.setdefault("price", loss_price * price_scale)
    return _lcc.run_profile(c, profile=prof, **kw)["unit_cost"]


def run(city, flat=0.60, ratio=3.0, **kw):
    """九参数双向推动，返回基准与排序后的明细"""
    lp = _tariff.loss_price(flat=flat, ratio=ratio)
    base = _unit(city, lp, **kw)
    rows = []
    for name, rng, lo, hi in CASES:
        a = _unit(city, lp, **lo, **kw)
        b = _unit(city, lp, **hi, **kw)
        rows.append({"name": name, "range": rng,
                     "low": a, "high": b, "d_low": a - base, "d_high": b - base,
                     "span": abs(a - b)})
    rows.sort(key=lambda r: -r["span"])
    return {"base": base, "rows": rows, "loss_price": lp}


SCALES = (0.90, 0.95, 1.00, 1.05, 1.10)
SHIFTS = (2, 1, 0, -1, -2)          # 正数 = 达产提前，负数 = 推后


def grid(city, scales=SCALES, shifts=SHIFTS, flat=0.60, ratio=3.0, **kw):
    """投资 × 达产的二维网格（2.23.0）

    单独推参数会低估风险：投资超支与工期延误在现实里同向发生，
    两者叠加后的度电成本区间比单参数敏感性宽一倍。
    """
    lp = _tariff.loss_price(flat=flat, ratio=ratio)
    mat = []
    for sh in shifts:
        mat.append([_unit(city, lp, shift=sh, inv_scale=sc, **kw) for sc in scales])
    base = _unit(city, lp, **kw)
    flat_row = [x for i, x in enumerate(mat) if shifts[i] == 0][0]
    diag = [mat[i][i] for i in range(min(len(shifts), len(scales)))]
    best_i = min(range(len(mat)), key=lambda i: min(mat[i]))
    worst_i = max(range(len(mat)), key=lambda i: max(mat[i]))
    return {
        "base": base, "scales": list(scales), "shifts": list(shifts), "mat": mat,
        "loss_price": lp,
        "best": min(min(r) for r in mat), "worst": max(max(r) for r in mat),
        "best_at": (scales[mat[best_i].index(min(mat[best_i]))], shifts[best_i]),
        "worst_at": (scales[mat[worst_i].index(max(mat[worst_i]))], shifts[worst_i]),
        "diag": diag,
        # 只动投资的整行（工期不变）与只动工期的整列（投资不变）
        "inv_only": flat_row,
        "shift_only": [r[scales.index(1.00)] for r in mat],
    }


# 投资超支与工期延误的分布假设（经验值，非实测）
MC_DEFAULTS = dict(
    n=4000, seed=42,
    mu_inv=1.05, sd_inv=0.08,          # 投资：均值超支 5%、标准差 8%
    mu_shift=-1.0, sd_shift=1.0,       # 工期：均值延误 1 年、标准差 1 年
    rho=0.6,                           # 正相关：超支的项目往往也拖期
    inv_lo=0.85, inv_hi=1.30,
)


def _lines(city, flat=0.60, ratio=3.0, scales=SCALES, shifts=SHIFTS, **kw):
    """对每个工期档，拟合度电成本与投资系数的直线（对 inv 近似严格线性）"""
    import numpy as np
    lp = _tariff.loss_price(flat=flat, ratio=ratio)
    lines = []
    for sh in shifts:
        ys = [_unit(city, lp, shift=sh, inv_scale=sc, **kw) for sc in scales]
        slope, icept = np.polyfit(scales, ys, 1)
        lines.append((float(icept), float(slope)))
    return lines, lp


def mc(city, **kw):
    """蒙特卡洛：给投资与工期配分布，算度电成本的分位数与超限概率（2.24.0）

    分布参数是经验假设，不是实测——这一点在文档里必须写明。
    计算用 5×5 网格拟合出的直线做插值，避免逐点重算。
    """
    import numpy as np
    p = dict(MC_DEFAULTS)
    p.update({k: v for k, v in kw.items() if k in MC_DEFAULTS})
    flat = kw.get("flat", 0.60)
    ratio = kw.get("ratio", 3.0)

    lines, lp = _lines(city, flat=flat, ratio=ratio)
    rng = np.random.default_rng(p["seed"])
    n = int(p["n"])
    z1 = rng.standard_normal(n)
    z2 = p["rho"] * z1 + (1 - p["rho"] ** 2) ** 0.5 * rng.standard_normal(n)

    inv = np.clip(p["mu_inv"] + p["sd_inv"] * z1, p["inv_lo"], p["inv_hi"])
    sh = np.clip(np.round(p["mu_shift"] + p["sd_shift"] * z2), -2, 2).astype(int)

    idx = {s: i for i, s in enumerate(SHIFTS)}
    icept = np.array([lines[idx[s]][0] for s in sh])
    slope = np.array([lines[idx[s]][1] for s in sh])
    u = icept + slope * inv

    qs = {q: float(np.percentile(u, q)) for q in (5, 10, 25, 50, 75, 90, 95)}
    base = _unit(city, lp)
    return {
        "base": base, "loss_price": lp, "n": n, "params": p,
        "samples_inv": inv, "samples_shift": sh, "samples": u,
        "mean": float(u.mean()), "sd": float(u.std()),
        "q": qs,
        "p_gt": {t: float((u > t).mean()) for t in (0.145, 0.15, 0.155, 0.16, 0.17)},
        "worst": float(u.max()), "best": float(u.min()),
        "corr": float(np.corrcoef(inv, u)[0, 1]),
    }


def summary(city, **kw):
    r = run(city, **kw)
    lines = [f"基准度电成本 {r['base']:.4f} 元/kWh（损耗电价 {r['loss_price']:.3f}）"]
    for x in r["rows"]:
        lines.append(f"  {x['name']:<6}{x['range']:<22}{x['d_low']:+.4f} ~ {x['d_high']:+.4f}"
                     f"　跨度 {x['span']:.4f}")
    return "\n".join(lines)
