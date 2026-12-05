# -*- coding: utf-8 -*-
"""全寿命周期成本（LCC, 2.16.0）

静态投资只回答"建要多少钱"，评审更关心"二十年总共要多少钱、每度电摊多少"。
LCC 把四笔账折算到同一时点：

  1. 初始投资（含建设期利息）——一次性
  2. 运维成本——按投资比例逐年发生
  3. 损耗成本——按年电量 × 线损率 × 电价
  4. 停电损失——按缺供电量 × 产电比（可靠性代价）

折现后相加，再除以全周期售电量，得到「度电输配电成本」，这是跨方案比较的公共尺子。
"""
from __future__ import annotations

DEFAULTS = dict(
    years=20,          # 计算期（年）
    rate=0.06,         # 折现率
    tmax=5600,         # 最大负荷利用小时
    loss_rate=0.058,   # 综合线损率
    om_rate=0.018,     # 年运维费率（占静态投资）
    price=0.60,        # 上网/购电电价 元/kWh（损耗电量按此计价）
    voell=8.0,         # 产电比 元/kWh（停电损失）
    saidi_min=52.0,    # 用户平均停电时间 min/a
    build_rate=0.05,   # 建设期利息系数
    resid_rate=0.05,   # 期末残值率
)


# 新城区逐年负荷与逐年投资（与《建设时序与过渡方案》表 2 一致），2.20.0 起用于电量侧爬坡
PROFILE = {2026: 60, 2027: 85, 2028: 110, 2029: 135, 2030: 165,
           2031: 195, 2032: 225, 2033: 260, 2034: 290, 2035: 319}
SCHEDULE = [(2026, 58000), (2027, 62000), (2028, 45000), (2029, 38000), (2030, 30000),
            (2031, 22000), (2032, 16000), (2033, 10000), (2034, 6000), (2035, 2680)]


def load_at(year, final=None, profile=None):
    """某年负荷（MW）。profile 给定或默认用 PROFILE，超出末年后取终期负荷。"""
    p = profile or PROFILE
    if year in p:
        v = float(p[year])
    elif year > max(p):
        v = float(p[max(p)])
    else:
        v = float(p[min(p)])
    return min(v, float(final)) if final else v


def asset_ratio(year, schedule=None):
    """某年末的资产投产比例（累计投资 / 总静态投资）"""
    sch = schedule or SCHEDULE
    tot = sum(i for _, i in sch)
    cum = sum(i for y, i in sch if y <= year)
    return cum / tot if tot else 1.0


def _pa(rate, years):
    """年金现值系数"""
    if rate <= 0:
        return float(years)
    return (1 - (1 + rate) ** -years) / rate


def run(city, **kw):
    p = dict(DEFAULTS)
    p.update({k: v for k, v in kw.items() if v is not None})

    inv0 = city.inv                                   # 静态投资 万元
    inv = inv0 * (1 + p["build_rate"])                # 含建设期利息

    e_year = city.load * p["tmax"] / 10.0             # 万 kWh（MW×h /10）
    e_loss = e_year * p["loss_rate"]
    e_short = e_year * p["saidi_min"] / (365 * 24 * 60)

    c_om = inv0 * p["om_rate"]
    c_loss = e_loss * p["price"]
    c_out = e_short * p["voell"]
    c_run = c_om + c_loss + c_out

    pa = _pa(p["rate"], p["years"])
    pv_run = c_run * pa
    pv_resid = inv * p["resid_rate"] / (1 + p["rate"]) ** p["years"]

    lcc = inv + pv_run - pv_resid
    e_total = e_year * p["years"]                     # 万 kWh
    unit = lcc * 1e4 / (e_total * 1e4)                # 元/kWh

    return {
        "years": p["years"], "rate": p["rate"],
        "inv_static": inv0, "inv": inv,
        "e_year": e_year, "e_loss": e_loss, "e_short": e_short,
        "c_om": c_om, "c_loss": c_loss, "c_out": c_out, "c_run": c_run,
        "pa": pa, "pv_run": pv_run, "pv_resid": pv_resid,
        "lcc": lcc, "e_total": e_total, "unit_cost": unit,
        "share_inv": inv / lcc * 100, "share_run": pv_run / lcc * 100,
        "share_out": c_out * pa / lcc * 100,
    }


def run_profile(city, profile=None, schedule=None, start_year=2027, base_year=2026, **kw):
    """电量侧爬坡口径：逐年算电量、损耗、停电与运维，逐年折现（2.20.0）

    原 run() 假设运营期 20 年都是终期满负荷，对新城区偏乐观——资产先到、负荷后到，
    前九年的负荷只有终期的 19%~91%，电量和运维都随之减少。
    """
    p = dict(DEFAULTS)
    p.update({k: v for k, v in kw.items() if v is not None})

    inv0 = city.inv
    inv = inv0 * (1 + p["build_rate"])
    years = p["years"]

    rows, e_sum = [], 0.0
    pv_om = pv_loss = pv_out = 0.0
    for i in range(years):
        y = start_year + i
        ld = load_at(y, city.load, profile)
        e = ld * p["tmax"] / 10.0
        om = inv0 * p["om_rate"] * asset_ratio(y, schedule)
        loss = e * p["loss_rate"] * p["price"]
        out = e * p["saidi_min"] / (365 * 24 * 60) * p["voell"]
        d = 1.0 / (1 + p["rate"]) ** (y - base_year)
        rows.append({"year": y, "load": ld, "e_year": e, "c_om": om, "c_loss": loss,
                     "c_out": out, "disc": d,
                     "pv_om": om * d, "pv_loss": loss * d, "pv_out": out * d})
        e_sum += e
        pv_om += om * d
        pv_loss += loss * d
        pv_out += out * d

    pv_run = pv_om + pv_loss + pv_out
    pv_resid = inv * p["resid_rate"] / (1 + p["rate"]) ** years
    lcc = inv + pv_run - pv_resid
    unit = lcc * 1e4 / (e_sum * 1e4)

    return {
        "years": years, "rate": p["rate"], "profile": True,
        "inv_static": inv0, "inv": inv,
        "e_year": e_sum / years, "c_om": pv_om / years, "c_loss": pv_loss / years,
        "c_out": pv_out / years, "c_run": pv_run / years,
        "pv_run": pv_run, "pv_om": pv_om, "pv_loss": pv_loss, "pv_out": pv_out,
        "pv_resid": pv_resid, "lcc": lcc, "e_total": e_sum, "unit_cost": unit,
        "rows": rows,
        "share_inv": inv / lcc * 100, "share_run": pv_run / lcc * 100,
        "load_factor": e_sum / (city.load * p["tmax"] / 10.0 * years),
    }


def compare(cities):
    """多方案对比：[(名称, city), ...] → 按 LCC 升序"""
    rows = []
    for name, c in cities:
        r = run(c)
        rows.append((name, c, r))
    rows.sort(key=lambda t: t[2]["lcc"])
    return rows
