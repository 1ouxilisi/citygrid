# -*- coding: utf-8 -*-
"""分期建设的资金时间价值（2.19.0）

LCC 把 289,672 万元当成第 0 年一次投下，再乘 5% 建设期利息。真实的新城区是十年分三批建的：
2026 年投 5.8 亿、2035 年只投 2,680 万。钱晚花一年，就少付一年利息、少担一年风险。

本模块只做一件事：把同一笔钱按实际节奏投放，折现回 2026 年初，看现值差多少。
不改变终期形态，不改变供电能力，只回答「同样的规模，早投和晚投差多少钱」。
"""
from __future__ import annotations

from . import lcc as _lcc

# 新城区逐年投资（万元），与《建设时序与过渡方案》表 2 一致
SCHEDULE = [
    (2026, 58000), (2027, 62000), (2028, 45000), (2029, 38000), (2030, 30000),
    (2031, 22000), (2032, 16000), (2033, 10000), (2034, 6000), (2035, 2680),
]


def pv(schedule=None, rate=0.06, base_year=None):
    """按年折现回基准年，返回逐年现值明细与合计（万元）"""
    sch = list(schedule or SCHEDULE)
    b0 = base_year if base_year is not None else sch[0][0]
    rows, cum = [], 0.0
    for y, inv in sch:
        d = 1.0 / (1 + rate) ** (y - b0)
        v = inv * d
        cum += v
        rows.append({"year": y, "inv": inv, "disc": d, "pv": v, "cum_pv": cum})
    return {"rows": rows, "pv": cum, "total": sum(r["inv"] for r in rows),
            "rate": rate, "base_year": b0}


def defer_value(amount, years=1, rate=0.06):
    """一笔钱推迟 years 年的现值收益（万元）"""
    return amount * (1 - 1.0 / (1 + rate) ** years)


def compare(city, schedule=None, profile=None, **kw):
    """一次投 vs 分期投：LCC、度电成本与差额。

    profile=True 时两边都用「电量侧爬坡」口径（资产先到、负荷后到），
    此时运维与电量完全相同，差额纯粹是资金时间价值。
    """
    p = dict(_lcc.DEFAULTS)
    p.update({k: v for k, v in kw.items() if v is not None})

    if profile:
        lump = _lcc.run_profile(city, schedule=schedule, **p)   # 爬坡口径
    else:
        lump = _lcc.run(city, **p)                              # 原口径：一次投 + 建设期利息

    sch = pv(schedule, rate=p["rate"])
    # 分期口径：把 LCC 里的投资现值换成实际投放的现值，其余（运维/损耗/停电/残值）不变
    inv_phased = sch["pv"]
    pv_resid = inv_phased * p["resid_rate"] / (1 + p["rate"]) ** p["years"]
    lcc_phased = inv_phased + lump["pv_run"] - pv_resid
    e_total = lump["e_total"]
    unit_phased = lcc_phased * 1e4 / (e_total * 1e4)

    return {
        "profile": bool(profile), "lump": lump, "phased": {
            "inv": inv_phased, "pv_resid": pv_resid,
            "lcc": lcc_phased, "unit_cost": unit_phased,
        },
        "schedule": sch,
        "d_inv": lump["inv"] - inv_phased,
        "d_lcc": lump["lcc"] - lcc_phased,
        "d_unit": lump["unit_cost"] - unit_phased,
        "d_ratio": (lump["lcc"] - lcc_phased) / lump["lcc"] if lump["lcc"] else 0.0,
    }


def summary(city, **kw):
    r = compare(city, **kw)
    L, F = r["lump"], r["phased"]
    return (f"一次投：投资现值 {L['inv']:,.0f} 万、LCC {L['lcc']:,.0f} 万、度电 {L['unit_cost']:.4f} 元/kWh\n"
            f"分期投：投资现值 {F['inv']:,.0f} 万、LCC {F['lcc']:,.0f} 万、度电 {F['unit_cost']:.4f} 元/kWh\n"
            f"差额：{r['d_inv']:,.0f} 万元（LCC 降 {r['d_ratio']*100:.1f}%、度电降 {r['d_unit']:.4f} 元/kWh）")
