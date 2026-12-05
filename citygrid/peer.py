# -*- coding: utf-8 -*-
"""横向位置：负荷密度与单站供荷的分位对比（2.33.0）

全项目有一个问题一直被绕过：这套方案的密度水平在同行里算高还是低？
如果低，那 2.30 的容载比死区、2.31 的第 3 座无位置，就不是设计水平问题，
而是「低密度新城 + 50MVA 标准站型」这个组合的算术结果。

两个指标都只用比值，绕开样本口径差异：
  负荷密度 = peak_mw / area_km2（MW/km²）
  单站供荷 = peak_mw / n110（MW/座）

可比性分层：
  全域型（县域/地级市）— 行政面积含大量乡村，密度被稀释 5~20 倍，只能看单站供荷
  城市型（市辖区/新区）— 建成区口径，密度可比
"""
from __future__ import annotations

import json
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
_PATHS = [os.path.join(_HERE, "..", "..", "..", "真实样本", "samples.json"),
          os.path.join(_HERE, "examples", "samples.json")]
URBAN_SCOPE = ("市辖区", "新区")


def load(path=None):
    for p in ([path] if path else _PATHS):
        if p and os.path.exists(p):
            d = json.load(open(p, encoding="utf-8"))
            return d.get("samples", d) if isinstance(d, dict) else d
    return []


def density(rows=None):
    """负荷密度（MW/km²），只有面积与最高负荷都有的样本才有值"""
    out = []
    for r in (rows if rows is not None else load()):
        a, p = r.get("area_km2"), r.get("peak_mw")
        if a and p:
            out.append({"name": r.get("name"), "scope": r.get("scope", ""),
                        "den": p / a, "per": (p / r["n110"]) if r.get("n110") else None,
                        "pop": r.get("pop_wan")})
    return out


def per_station(rows=None):
    out = []
    for r in (rows if rows is not None else load()):
        p, n = r.get("peak_mw"), r.get("n110")
        if p and n:
            out.append({"name": r.get("name"), "scope": r.get("scope", ""),
                        "per": p / n, "den": (p / r["area_km2"]) if r.get("area_km2") else None})
    return out


def urban(rows=None, floor=3.0):
    """建成区口径子集：密度 ≥3 MW/km²。低于此值的样本行政面积里含大量乡村，
    密度被稀释 5~20 倍（如某区 975km² 全域 1.52），与新城建设用地口径不可比。"""
    return [r for r in density(rows) if r["den"] >= floor]


def rank(value, arr):
    """value 在 arr 中的百分位（含 value 自身）"""
    a = sorted([v for v in arr if v is not None])
    if not a:
        return None
    lo = sum(1 for v in a if v < value)
    return (lo + 0.5 * sum(1 for v in a if v == value) + 0.5) / (len(a) + 1)


def city_values(city):
    """本项目对应的两个指标"""
    den = city.load / city.c.get("area_km2", 60.0)
    n110 = city.c.get("n110") or city.n110
    return {"den": den, "per": city.load / n110, "per6": city.load / max(1, n110 - 1),
            "load": city.load, "n110": n110}


def slot(city, n=None, lo=1.9, hi=2.1):
    """合规所需单站容量区间，与标准站型对照——本项目落在哪一档的空档里"""
    n = n or (city.c.get("n110") or city.n110)
    need = (city.load * lo / n, city.load * hi / n)
    std = [100.0, 126.0, 150.0]
    fit = [x for x in std if need[0] <= x <= need[1]]
    return {"n": n, "need": need, "std": std, "fit": fit,
            "gap": None if fit else (need[0], need[1]),
            "r_at": {x: x * n / city.load for x in std}}


def summary(city, **kw):
    cv = city_values(city)
    urb = urban()
    pers = per_station()
    ud = [r["den"] for r in urb]
    pv = [r["per"] for r in pers]
    return {"city": cv,
            "urban": sorted(urb, key=lambda x: x["den"]),
            "per": sorted(pers, key=lambda x: x["per"]),
            "den_min": min(ud), "den_max": max(ud),
            "den_pct": rank(cv["den"], ud + [cv["den"]]),
            "per_min": min(pv), "per_max": max(pv),
            "per_pct": rank(cv["per"], pv + [cv["per"]]),
            "n_den": len(ud), "n_per": len(pv)}
