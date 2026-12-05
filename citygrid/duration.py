# -*- coding: utf-8 -*-
"""停电时长分布：SAIDI 一个数不够（2.29.0）

2.28.0 留了一个口子：SAIDI 是年平均，把「闪断」和「长时停电」同价处理。
数据中心的 99.999% 怕的不是一年累计 52min，而是一次停 4 小时。本模块补这一维。

做法：把 SAIDI 拆成 频次 × 单次时长 的分布，损失按「时长—损失曲线」逐次累加，
而不是用「SAIDI/60 × 产电比」一刀切。

    L = Σ_kind  P_kind × Σ_i  n_i × f_kind(t_i) × voell_kind

f(t) 是分段线性的等效停电小时数：短时中断多数只是重启，超过某个门槛才真停产。

三件要说清的事：
  1. 曲线是文献经验形状（CIGRE/EPRI 一类的阶跃特征），具体拐点不是本项目实测，
     所以只用于比较不同分布之间的**相对**大小，不用于给绝对值背书。
  2. 四套分布都严格等于 52min/年，用来证明「同一个 SAIDI，损失可以差几倍」。
  3. 提档措施按等比例缩频次、不改变单次时长，这是它的能力边界——抢修时限才是长尾的解。
"""
from __future__ import annotations

from . import econcurve as _ec
from . import lcc as _lcc
from .zrel import ZONE_NAME, _zones

# 时长—损失曲线：(单次停电分钟, 等效停电小时)。末段之外按最后一段斜率外推。
CURVES = {
    "res": [(0, 0.0), (5, 0.006), (30, 0.060), (120, 0.300), (240, 0.700), (480, 1.600)],
    "com": [(0, 0.0), (5, 0.012), (30, 0.110), (120, 0.550), (240, 3.600), (480, 8.000)],
    "ind": [(0, 0.0), (5, 0.030), (30, 0.220), (120, 1.000), (240, 3.800), (480, 9.000)],
    "dc": [(0, 0.0), (15, 0.000), (30, 0.400), (120, 1.600), (240, 6.000), (480, 13.000)],
}
KIND_NAME = {"res": "居民", "com": "商业", "ind": "一般工业", "dc": "数据中心"}

# 四套分布，(单次分钟, 年频次)，Σ 频次×时长 一律 = 52.0
PROFILES = [
    ("常规型", [(52.0 / 6.0, 6.0)]),
    ("高频短时", [(4.0, 13.0)]),
    ("低频长时", [(26.0, 2.0)]),
    ("偶发长停", [(240.0, 0.2), (1.0, 4.0)]),
]


def f(kind, t, curves=None):
    """单次停电 t 分钟的等效停电小时数（分段线性，末段外推）"""
    pts = (curves or CURVES).get(kind) or CURVES["res"]
    if t <= pts[1][0]:
        return pts[1][1] * (t / pts[1][0]) if pts[1][0] else 0.0
    for (t0, v0), (t1, v1) in zip(pts, pts[1:]):
        if t <= t1:
            return v0 + (v1 - v0) * (t - t0) / (t1 - t0)
    (t0, v0), (t1, v1) = pts[-2], pts[-1]
    return v1 + (v1 - v0) * (t - t1) / (t1 - t0)


def saidi(pts):
    """分布折算的年 SAIDI（分钟）。pts 为 [(单次分钟, 年频次), ...]"""
    return sum(t * n for t, n in pts)


def expect(pts, kind, curves=None):
    """该分布下此类用户的年等效停电小时数"""
    return sum(n * f(kind, t, curves) for t, n in pts)


def compare(city, profiles=None, voell_by_type=None, curves=None, **kw):
    """四套分布 × 四类用户的年损失与现值"""
    p = dict(_lcc.DEFAULTS)
    p.update({k: v for k, v in kw.items() if v is not None})
    pa = _lcc._pa(p["rate"], p["years"])
    table = dict(_ec.DEFAULT_VOELL_BY_TYPE)
    table.update(voell_by_type or {})

    loads = {z["type"]: z["load"] for z in _zones(city)}
    # 数据中心从产业区切一块出来（默认 16% 产业负荷）
    dc_mw = float(city.c.get("dc_mw") or 0) or loads.get("ind", 0.0) * 0.16
    loads["ind"] = max(0.0, loads.get("ind", 0.0) - dc_mw)
    loads["dc"] = dc_mw

    rows, out = [], []
    for name, prof in (profiles or PROFILES):
        rec = {"name": name, "saidi": saidi(prof), "kinds": {}, "c_year": 0.0,
               "tail4h": tail(prof, 240.0), "n_year": sum(n for _, n in prof)}
        for kind, mw in loads.items():
            if mw <= 0:
                continue
            h = expect(prof, kind, curves)
            c = 0.1 * mw * h * table.get(kind, _ec.DEFAULT_VOELL)   # 万元/年
            rec["kinds"][kind] = {"load": mw, "hours": h, "c_year": c,
                                  "voell": table.get(kind, _ec.DEFAULT_VOELL)}
            rec["c_year"] += c
        rec["pv"] = rec["c_year"] * pa
        out.append(rec)
    base = min(r["c_year"] for r in out) or 1.0
    for r in out:
        r["ratio"] = r["c_year"] / base
    return {"rows": out, "dc_mw": dc_mw, "pa": pa, "voell_eq": table}


LINEAR = {k: [(0, 0.0), (60, 1.0)] for k in CURVES}


def linear_check(city, profiles=None, **kw):
    """把曲线换成线性 f=t/60，四套分布应给出同一损失（校验用）"""
    return compare(city, profiles, curves=LINEAR, **kw)


def residual(profile, target_min, curves=None, loads=None, voell=None):
    """按等比例缩频次到目标 SAIDI 后，各类用户的年损失（万元）。

    这是提档措施的能力边界：它只减次数，不改单次时长，所以长尾仍然在。
    """
    k = target_min / saidi(profile[1])
    loads = loads or {}
    voell = voell or {}
    out = {}
    for kind, mw in loads.items():
        hours = expect(profile[1], kind, curves) * k
        out[kind] = {"k": k, "hours": hours, "c_year": 0.1 * mw * hours * voell.get(kind, 0.0)}
    return out


def tail(pts, t_min):
    """单次时长 ≥ t_min 的年停电次数"""
    return sum(n for t, n in pts if t >= t_min)


def summary(city, **kw):
    r = compare(city, **kw)
    rows = r["rows"]
    worst = max(rows, key=lambda x: x["c_year"])
    best_ = min(rows, key=lambda x: x["c_year"])
    dc = {x["name"]: x["kinds"].get("dc", {}).get("c_year", 0.0) for x in rows}
    res = {x["name"]: x["kinds"].get("res", {}).get("c_year", 0.0) for x in rows}
    return {
        "rows": rows, "pa": r["pa"],
        "best": best_["name"], "worst": worst["name"],
        "spread": worst["c_year"] / (best_["c_year"] or 1.0),
        "dc": dc, "res": res,
        "dc_spread": (max(dc.values()) / (min(dc.values()) or 1.0)) if dc else 1.0,
    }
