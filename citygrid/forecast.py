# -*- coding: utf-8 -*-
"""负荷预测的区间与站数的不可逆（2.30.0）

全项目的起点是 319.26MW，但它是「密度 5.32MW/km² × 60km²」算出来的一个点，没有区间。
本模块用四路独立算法交叉校验这个点，再把区间灌进站数与容载比，回答两个问题：

  1. 319MW 站得住吗？（四法交叉，看它落在什么位置）
  2. 站错了会怎样？（负荷 ±20% 时容载比、110kV 站数、度电成本怎么变）

为什么要做：站数一旦建成不可逆，而负荷预测是所有规划参数里最不确定的一个。
2.10.0 起「容载比 2.26 超 B/T 50293 的 2.0」一直是本包唯一的硬伤，本模块给出它的另一种读法：
不是站不够，是负荷相对容量偏小——而容量被站址锁死在 2 座。

四法的口径与局限：
  密度指标法  —— 现行值，本质是把总负荷摊到面积上，循环论证，只能当锚
  人均电量法  —— 人口 × 样本人均用电量 ÷ 年最大负荷利用小时
  类比容量法  —— 人口 × 同类城市「最大负荷/人口」的中位数
  容载比反推  —— 不是预测，是指标倒推：要 220kV 合规，负荷至少得到多少
"""
from __future__ import annotations

import json
import math
import os

from . import econcurve as _ec

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE_PATH = os.path.join(HERE, "..", "..", "真实样本", "samples.json")
FALLBACK = os.path.join(HERE, "examples", "samples.json")


def samples(path=None):
    """读真实样本，返回人均用电量、负荷密度、负荷人口比、年利用小时"""
    for p in [path, SAMPLE_PATH, FALLBACK]:
        if p and os.path.exists(p):
            raw = json.load(open(p, encoding="utf-8"))
            break
    else:
        return []
    out = []
    for s in raw.get("samples", []):
        pop, kwh, peak, area = (s.get("pop_wan"), s.get("kwh_yi"),
                                s.get("peak_mw"), s.get("area_km2"))
        if not (pop and kwh and peak):
            continue
        rec = {
            "name": s.get("name"), "province": s.get("province"),
            "scope": s.get("scope"), "pop_wan": float(pop),
            "kwh_yi": float(kwh), "peak_mw": float(peak),
            "area_km2": float(area) if area else None,
            "kwh_per_capita": float(kwh) * 1e8 / (float(pop) * 1e4),
            "peak_per_capita_kw": float(peak) * 1000.0 / (float(pop) * 1e4),
            "density": (float(peak) / float(area)) if area else None,
            "tmax": float(kwh) * 1e8 / (float(peak) * 1e3),
        }
        out.append(rec)
    return out


def _pct(vals, q):
    v = sorted(vals)
    if not v:
        return 0.0
    i = (len(v) - 1) * q
    lo, hi = int(math.floor(i)), int(math.ceil(i))
    return v[lo] + (v[hi] - v[lo]) * (i - lo)


def stats(vals):
    return {"n": len(vals), "p10": _pct(vals, .10), "p50": _pct(vals, .50),
            "p90": _pct(vals, .90), "min": min(vals) if vals else 0.0,
            "max": max(vals) if vals else 0.0}


def _near(sm, pop_wan, k=4):
    """按人口取最接近的 k 个样本"""
    return sorted(sm, key=lambda s: abs(s["pop_wan"] - pop_wan))[:k]


def bands(city, pop_wan=30.0, tmax=None, path=None):
    """四路算法给出的负荷区间（MW）"""
    sm = samples(path)
    tmax = tmax or _lcc_tmax(city)
    base = city.load
    rows = []

    # 1 密度指标法：现行值
    rows.append({"name": "密度指标法", "mw": base, "note": f"{city.den:.2f} MW/km² × 面积",
                 "kind": "anchor"})

    if sm:
        per = stats([s["kwh_per_capita"] for s in sm])
        ppc = stats([s["peak_per_capita_kw"] for s in sm])
        tm = stats([s["tmax"] for s in sm])
        near = _near(sm, pop_wan)

        # 2 人均电量法
        kwh = pop_wan * 1e4 * per["p50"]          # kWh
        rows.append({"name": "人均电量法", "mw": kwh / tmax / 1e3,
                     "note": f"{pop_wan:.0f} 万人 × {per['p50']:,.0f} kWh ÷ {tmax:,.0f} h "
                             f"（样本 Tmax 中位 {tm['p50']:,.0f}）", "kind": "calc"})
        # 3 类比容量法
        rows.append({"name": "类比容量法", "mw": pop_wan * 1e4 * ppc["p50"] / 1e3,
                     "note": f"{pop_wan:.0f} 万人 × {ppc['p50']:.3f} kW/人"
                             f"（{len(near)} 个同规模样本）", "kind": "calc"})

    # 4 容载比反推：要 220kV 合规，负荷得多少
    rows.append({"name": "容载比反推", "mw": city.cap220 / 2.0,
                 "note": f"{city.cap220:,.0f} MVA ÷ 2.0（GB/T 50293 上限）", "kind": "index"})

    mws = [r["mw"] for r in rows]
    return {"rows": rows, "base": base, "pop_wan": pop_wan, "tmax": tmax,
            "min": min(mws), "max": max(mws), "p50": _pct(mws, .5),
            "lo": _pct(mws, .15), "hi": _pct(mws, .85)}


def _lcc_tmax(city):
    from . import lcc
    return float(lcc.DEFAULTS["tmax"])


def station_effect(city, loads=None, **kw):
    """给定负荷，算 220kV 容载比、110kV 需求站数、投资与度电成本"""
    from . import lcc
    base = city.load
    loads = loads or [base * f for f in (0.80, 0.85, 0.90, 0.95, 1.00, 1.05, 1.10, 1.15, 1.20)]
    p = dict(lcc.DEFAULTS)
    p.update({k: v for k, v in kw.items() if v is not None})

    out = []
    for L in loads:
        r220 = city.cap220 / L
        # 110kV 站数：优先取落在容载比合规窗口里的，无解时取最接近 2.0 的
        cap1 = city.t110["mva"] * 2
        n110, best = None, None
        for n in range(5, 11):
            r = n * cap1 / L
            d = 0.0 if 1.9 <= r <= 2.1 else abs(r - 2.0)
            if best is None or d < best:
                n110, best = n, d
        # 投资：站本体按站数增量，配网与线路按负荷变动（可变部分取配网的 60%）
        d_inv = (n110 - 6) * city.st_cost_110 + (L / base - 1.0) * city.other_inv * 0.60
        inv = city.inv + d_inv
        e = econcurve_point(city, L, inv, p)
        out.append({"load": L, "scale": L / base, "r220": r220,
                    "n110": n110, "cap110": n110 * city.t110["mva"] * 2,
                    "r110": (n110 * city.t110["mva"] * 2) / L,
                    "d_inv": d_inv, "inv": inv, "unit": e,
                    "ok220": r220 <= 2.0, "ok110": 1.9 <= (n110 * city.t110["mva"] * 2) / L <= 2.1})
    return out


def econcurve_point(city, load, inv, p=None):
    """度电成本：复用 2.20.0 拟合的直线 u = 0.0160 + 0.1185 × inv_scale（云南电价口径）"""
    return 0.0160 + 0.1185 * (inv / city.inv)


def window(city, n_min=4, n_max=10, r_lo=1.9, r_hi=2.1):
    """容载比的合规窗口：每个站数只在某一段负荷区间内合规，区间之间是死区"""
    cap1 = city.t110["mva"] * 2          # 单站两台主变
    rows, gaps = [], []
    for n in range(n_min, n_max + 1):
        lo, hi = n * cap1 / r_hi, n * cap1 / r_lo
        rows.append({"n": n, "cap": n * cap1, "lo": lo, "hi": hi})
    for a, b in zip(rows, rows[1:]):
        if b["lo"] > a["hi"]:
            gaps.append({"from": a["hi"], "to": b["lo"], "width": b["lo"] - a["hi"],
                         "n_from": a["n"], "n_to": b["n"]})
    lo220, hi220 = city.cap220 / 2.0, city.cap220 / 1.5
    hit = [g for g in gaps if g["from"] <= city.load <= g["to"]]
    return {"rows": rows, "gaps": gaps, "r220": (lo220, hi220),
            "hit": hit, "load": city.load,
            "in110": [r for r in rows if r["lo"] <= city.load <= r["hi"]],
            "ok220": city.load >= lo220}


def summary(city, **kw):
    b = bands(city, **kw)
    eff = station_effect(city, [b["lo"], b["base"], b["hi"]], **kw)
    tot = sum(r["mw"] for r in b["rows"]) 
    w = window(city)
    return {"bands": b, "effect": eff, "window": w,
            "spread": (b["max"] / b["min"]) if b["min"] else 1.0,
            "mean": tot / len(b["rows"])}
