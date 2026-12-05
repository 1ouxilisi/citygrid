# -*- coding: utf-8 -*-
"""超支口径的辨析与分布标定（2.27.0）

2.24.0 给投资超支配了「均值 1.05、σ 0.08」，当时注明是经验取值。翻公开资料后发现，
这个数不是「拍得不准」，而是**三个不同口径的混合**——「超支」在工程里指三件不同的事：

  final   决算 / 概算      业主视角，LCC 该用这个。国家能源局监管 18 项重点工程：均未超概算，
                            多数节余 10~20%
  bid     结算 / 合同价     施工承包视角。江苏 42 个已审计 220kV 项目：全部超，平均 +30.58%
  est     概算 / 估算       前期深度不足的代价。电监会 28 项典型项目：最高超 50.15%

三者方向都不一样，混在一起就没法解释。本模块按口径分开标定分布。
"""
from __future__ import annotations

import copy

from . import lcc as _lcc

# 三口径的经验分布（由公开统计反推，见文档表 1）
BASES = {
    "final": {
        "name": "决算 / 概算（业主口径）",
        "kind": "norm", "mean": 0.885, "sd": 0.075, "lo": 0.70, "hi": 1.05,
        "n": 18,
        "src": "国家能源局《德宝直流等 10 项》《锦苏直流等 8 项》典型电网工程投资成效监管报告（2015、2016）；"
               "18 项重点工程造价控制均未超概算，7/8 项决算较概算节余 10%~20%",
        "note": "样本偏重点工程，造价控制优于一般配网项目",
    },
    "bid": {
        "name": "结算 / 合同价（承包口径）",
        "kind": "lognorm", "median": 1.22, "sigma": 0.35, "lo": 1.00, "hi": 3.00,
        "n": 42,
        "src": "《输变电工程结算管理与造价控制分析》（会计之友 2015 年第 23 期）；"
               "江苏 2011—2013 年 42 个已审计 220kV 输变电工程，送审价超合同价平均 30.58%，"
               "区间 22.55%~193.98%",
        "note": "样本量大、专业对口，是唯一可以直接拟合分布的一组",
    },
    "est": {
        "name": "概算 / 估算（前期口径）",
        "kind": "norm", "mean": 1.10, "sd": 0.18, "lo": 0.90, "hi": 1.60,
        "n": 28,
        "src": "电监会《电力工程典型项目造价情况通报》（2013）；28 项典型项目中，"
               "电网工程概算超估算最高 50.15%（上海外三送出）、37.83%（青海热水变电站）",
        "note": "只有最高值，均值与离散度由最高值反推，可靠性最弱",
    },
}

FIT_SCALES = (0.8, 0.9, 1.0, 1.1, 1.3, 1.6, 2.0)


def _fit(city, loss_price, **kw):
    """度电成本对投资系数的直线（实测严格线性，外推到 2 倍误差仍为 0）"""
    import numpy as np
    ys = []
    for s in FIT_SCALES:
        c = copy.copy(city)
        c.inv = city.inv * s
        ys.append(_lcc.run_profile(c, price=loss_price, **kw)["unit_cost"])
    slope, icept = np.polyfit(FIT_SCALES, ys, 1)
    return float(icept), float(slope)


def sample(base="bid", n=4000, seed=42):
    """按口径抽样投资系数"""
    import numpy as np
    b = BASES[base]
    rng = np.random.default_rng(seed)
    if b["kind"] == "lognorm":
        z = rng.standard_normal(n)
        s = b["median"] * np.exp(b["sigma"] * z)
    else:
        s = b["mean"] + b["sd"] * rng.standard_normal(n)
    return np.clip(s, b["lo"], b["hi"])


def mc(city, base="bid", loss_price=None, n=4000, seed=42, **kw):
    import numpy as np
    from . import tariff as _tariff
    lp = loss_price if loss_price is not None else _tariff.hourly_loss_price(
        _tariff.schedule("yn_2026_03"))
    icept, slope = _fit(city, lp, **kw)
    s = sample(base, n=n, seed=seed)
    u = icept + slope * s
    return {
        "base": base, "name": BASES[base]["name"], "n": n,
        "loss_price": lp, "icept": icept, "slope": slope,
        "scales": s, "units": u,
        "mean_s": float(s.mean()), "mean": float(u.mean()), "sd": float(u.std()),
        "q": {q: float(np.percentile(u, q)) for q in (10, 50, 90)},
        "p_gt": {t: float((u > t).mean()) for t in (0.14, 0.15, 0.16, 0.18)},
        "base_unit": icept + slope * 1.0,
    }


def compare(city, bases=("final", "est", "bid"), **kw):
    rows = []
    for b in bases:
        r = mc(city, base=b, **kw)
        rows.append({
            "key": b, "name": r["name"], "n": BASES[b]["n"],
            "mean_s": r["mean_s"], "p10": r["q"][10], "p50": r["q"][50], "p90": r["q"][90],
            "p_gt15": r["p_gt"][0.15], "p_gt16": r["p_gt"][0.16],
            "mean": r["mean"], "base_unit": r["base_unit"],
        })
    return {"rows": rows, "fit": _fit(city, kw.get("loss_price") or 0) if False else None}


def summary(city, **kw):
    r = compare(city, **kw)
    out = [f"{'口径':<26}{'样本':>6}{'均值系数':>10}{'P10':>9}{'P50':>9}{'P90':>9}{'P(>0.15)':>10}"]
    for x in r["rows"]:
        out.append(f"{x['name']:<26}{x['n']:>6}{x['mean_s']:>10.3f}{x['p10']:>9.4f}"
                   f"{x['p50']:>9.4f}{x['p90']:>9.4f}{x['p_gt15']*100:>9.1f}%")
    return "\n".join(out)
