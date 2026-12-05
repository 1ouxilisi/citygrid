# -*- coding: utf-8 -*-
"""可靠性—经济性曲线（2.17.0）

供电可靠率不是越高越好，也不是"够用就行"，它有一条经济上的最优线：
每提高一档可靠性要花一笔钱，换回的是停电损失减少。两者相加的最小值，就是该做到的档位。

本模块用九档工程配置（从"取消自动化"到"微网保供"）描出这条曲线，并回答两个问题：
  1. 现在这个配置在曲线的什么位置
  2. 要让"更高可靠性"变得划算，产电比得到多少
"""
from __future__ import annotations

from . import lcc as _lcc

# (名称, SAIDI 分钟/年, 相对本期方案的投资增量 万元, 措施说明)
LEVELS = [
    ("微网+储能保供", 12, +52000, "重点区域微网、储能支撑、第三回路进线"),
    ("双电源全覆盖", 18, +34000, "重要用户 100% 双电源，故障隔离 1min"),
    ("电缆化 80%", 27, +24000, "电缆化率 60%→80%，架空线全绝缘"),
    ("自动化提升", 39, +8000, "故障定位 3min→1min，遥控覆盖率 100%"),
    ("环网率 95%", 47, +3000, "环网率 85%→95%，增加联络点 10 处"),
    ("本期方案", 52, 0, "环网率 85%、自动化 100%、电缆化 60%"),
    ("环网率 65%", 96, -12000, "减少联络、架空为主"),
    ("环网率 45%", 180, -26000, "放射为主，仅主干设联络"),
    ("取消自动化", 260, -35000, "取消 DTU/FTU，故障靠人工巡线"),
]

DEFAULT_VOELL = 8.0

# 分区产电比（元/kWh）：居民按电量电费，商业按营业损失，产业按停产损失。
# 全区取单一值会把「数据中心与居民楼同价」这种明显失真带进结论，2.18.0 起按分区加权。
DEFAULT_VOELL_BY_TYPE = {"res": 10.0, "com": 30.0, "ind": 70.0}


def point(city, saidi, d_inv, voell=DEFAULT_VOELL, **kw):
    """单档总成本（相对本期方案的增量，万元；负值＝更省）"""
    p = dict(_lcc.DEFAULTS)
    p.update({k: v for k, v in kw.items() if v is not None})
    e_year = city.load * p["tmax"] / 10.0
    c_out = e_year * saidi / (365 * 24 * 60) * voell
    pa = _lcc._pa(p["rate"], p["years"])
    return {
        "saidi": saidi,
        "d_inv": d_inv,
        "c_out": c_out,
        "pv_out": c_out * pa,
        "total": d_inv * (1 + p["build_rate"]) + c_out * pa,
    }


def curve(city, voell=DEFAULT_VOELL, **kw):
    rows = []
    for name, saidi, d_inv, note in LEVELS:
        r = point(city, saidi, d_inv, voell=voell, **kw)
        r.update({"name": name, "note": note})
        rows.append(r)
    return rows


def best(rows, max_saidi=None):
    """总成本最低的档。给 max_saidi 时只在「不低于该可靠度」的档里找（合规约束下的最优）。"""
    pool = [r for r in rows if max_saidi is None or r["saidi"] <= max_saidi]
    if not pool:
        return None
    return min(pool, key=lambda r: r["total"])


def zonal(city, voell_by_type=None):
    """按分区产电比加权，返回各区负荷、区内最优档与全区等效产电比。

    停电损失与负荷成正比，所以「分区各自的产电比」可以精确合成一个等效值：
        voell_eq = Σ(load_i × voell_i) / Σ load_i
    等效值不是近似，加权后与逐区求和完全相等。
    """
    table = dict(DEFAULT_VOELL_BY_TYPE)
    table.update(voell_by_type or {})
    ds = city.c.get("districts") or []
    raw = [float(d.get("area_km2", 0)) * float(d.get("density", 0)) for d in ds]
    s_raw = sum(raw) or 1.0
    rows, wsum, lsum = [], 0.0, 0.0
    for d, r in zip(ds, raw):
        load = city.load * r / s_raw
        v = table.get(d.get("type"), DEFAULT_VOELL)
        b = best(curve(city, voell=v))
        rows.append({
            "name": d.get("name", ""), "type": d.get("type", ""),
            "area_km2": d.get("area_km2", 0), "density": d.get("density", 0),
            "load": load, "voell": v, "best_saidi": b["saidi"], "best_name": b["name"],
        })
        wsum += load * v
        lsum += load
    return {"rows": rows, "voell_eq": wsum / lsum if lsum else DEFAULT_VOELL,
            "total_load": lsum}


def breakeven(city, a, b, **kw):
    """两档等效时需要的产电比（元/kWh）：A 档多花的钱 ÷ A 档少停的电。"""
    p = dict(_lcc.DEFAULTS)
    p.update({k: v for k, v in kw.items() if v is not None})
    e_year = city.load * p["tmax"] / 10.0
    pa = _lcc._pa(p["rate"], p["years"])
    d_inv = (a["d_inv"] - b["d_inv"]) * (1 + p["build_rate"])       # A 多花的投资
    d_e = e_year * (b["saidi"] - a["saidi"]) / (365 * 24 * 60)      # A 每年少停的电
    if d_e <= 0:
        return None
    return d_inv / (d_e * pa)      # 万元 / 万kWh = 元/kWh
