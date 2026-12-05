# -*- coding: utf-8 -*-
"""损耗电价的分时修正（2.21.0）

LCC 一直用 0.60 元/kWh 这个单一电价乘损耗电量。这等于假设损耗和用电一样均匀分布在一天里。
但损耗与电流平方成正比：峰时负荷 1.0、损耗就是 1.0；谷时负荷 0.45、损耗只有 0.2。
损耗自己会往峰时段堆，所以它的"平均电价"必然高于电量的平均电价。

本模块按峰平谷时段与负荷形状算这个加权电价，再重算 LCC 与度电成本。

电价取值：平价 0.60 元/kWh（沿用 DEFAULTS.price），峰谷比 3:1 构造峰 0.90、谷 0.40。
这是示意值，实际以当地目录电价替换——本模块的价值在方法，不在具体价目。
"""
from __future__ import annotations

from . import lcc as _lcc

# 时段：峰 8h、平 8h、谷 8h（时长占比相等）
PERIODS = ("peak", "flat", "valley")
HOURS = {"peak": 8.0, "flat": 8.0, "valley": 8.0}

# 典型新城区日负荷形状（相对峰值的标幺值）：商业+居住混合，晚峰明显
SHAPE = {"peak": 1.00, "flat": 0.75, "valley": 0.45}


def prices(flat=0.60, ratio=3.0):
    """按峰谷比构造三档电价：峰 = flat×√ratio，谷 = flat/√ratio"""
    import math
    k = math.sqrt(max(ratio, 1.0))
    return {"peak": flat * k, "flat": flat, "valley": flat / k}


def loss_price(flat=0.60, ratio=3.0, shape=None, hours=None):
    """损耗电量的加权电价（元/kWh）

    损耗 ∝ I² ∝ 负荷²，所以权重是 p²×t，不是 p×t。
        k = Σ(t·p²·c) / Σ(t·p²)
    """
    sh = dict(SHAPE)
    sh.update(shape or {})
    hs = dict(HOURS)
    hs.update(hours or {})
    pr = prices(flat, ratio)
    num = sum(hs[k] * sh[k] ** 2 * pr[k] for k in PERIODS)
    den = sum(hs[k] * sh[k] ** 2 for k in PERIODS)
    return num / den if den else flat


def run_profile(city, flat=0.60, ratio=3.0, shape=None, hours=None, **kw):
    """用分时加权的损耗电价重算爬坡口径 LCC（其余参数不变）"""
    lp = loss_price(flat=flat, ratio=ratio, shape=shape, hours=hours)
    kw.setdefault("price", lp)
    r = _lcc.run_profile(city, **kw)
    r["loss_price"] = lp
    r["flat_price"] = flat
    r["ratio"] = ratio
    r["uplift"] = lp / flat - 1.0
    return r


def compare(city, flat=0.60, ratios=(1.0, 2.0, 3.0, 4.0), **kw):
    """峰谷价差扫描：不同峰谷比下的损耗电价、LCC 与度电成本"""
    base = _lcc.run_profile(city, price=flat, **kw)
    rows = []
    for rt in ratios:
        r = run_profile(city, flat=flat, ratio=rt, **kw)
        rows.append({
            "ratio": rt, "loss_price": r["loss_price"],
            "c_loss_year": r["c_loss"], "lcc": r["lcc"], "unit_cost": r["unit_cost"],
            "d_lcc": r["lcc"] - base["lcc"], "d_unit": r["unit_cost"] - base["unit_cost"],
        })
    return {"base": base, "rows": rows, "loss_price": loss_price(flat, 3.0)}


def summary(city, flat=0.60, ratio=3.0, **kw):
    r = compare(city, flat=flat, ratios=(ratio,), **kw)
    b, x = r["base"], r["rows"][0]
    return (f"单一电价：损耗电价 {flat:.2f}、LCC {b['lcc']:,.0f} 万、度电 {b['unit_cost']:.4f} 元/kWh\n"
            f"分时加权：损耗电价 {x['loss_price']:.3f}（+{x['loss_price']/flat-1:.1%}）、"
            f"LCC {x['lcc']:,.0f} 万、度电 {x['unit_cost']:.4f} 元/kWh\n"
            f"差额：LCC {x['d_lcc']:+,.0f} 万、度电 {x['d_unit']:+.4f} 元/kWh")


# ===================== 2.26.0 电价本地化 =====================
# 上面那套「平价 × √峰谷比」是示意值，用来演示方法。真实目录电价不是这么长的：
# 云南是「平时段电价为基准，峰 +50%、谷 −50%」，而且输配电价、线损、系统运行费、
# 政府性基金及附加不参与浮动——所以名义峰谷比 3:1，实际到手只有 1.8:1 左右。
#
# 三套价目（1-10kV 两部制工商业，元/kWh），差别大得有必要同时给出：
#   yn_2026_03 云南电网代理购电（云发改价格〔2026〕51 号口径）平 0.4966 / 峰 0.6410 / 谷 0.3521
#   bs_2026_10 保山电力龙陵分公司（地方电网，同省不同价）平 0.3269 / 峰 0.4006 / 谷 0.2536
#   schematic  本报告早期用的示意价（平 0.60、峰谷比 3:1 几何构造）

# 24 小时档位：云南 2026-03-01 起，峰 7-9/18-24、平 0-2/6-7/9-12/16-18、谷 2-6/12-16
HOUR_TIER_YN = (
    ["flat"] * 2 + ["valley"] * 4 + ["flat"] * 1 + ["peak"] * 2 + ["flat"] * 3
    + ["valley"] * 4 + ["flat"] * 2 + ["peak"] * 6
)

# 新城区 24 小时负荷形状（标幺，晚 19 时为峰）：居住晚峰 + 商业午间 + 产业基荷的合成
HOUR_LOAD = [
    0.62, 0.58, 0.55, 0.53, 0.54, 0.57, 0.65, 0.78, 0.88, 0.94, 0.96, 0.93,
    0.86, 0.84, 0.87, 0.90, 0.92, 0.95, 0.99, 1.00, 0.98, 0.94, 0.84, 0.72,
]

SCHEDULES = {
    "schematic": {
        "name": "示意价（几何构造，峰谷比 3:1）",
        "peak": 0.60 * 3 ** 0.5, "flat": 0.60, "valley": 0.60 / 3 ** 0.5,
        "tiers": HOUR_TIER_YN, "ratio_nominal": 3.0,
        "source": "本报告 2.21.0 构造值，非目录电价", "region": "—",
    },
    "yn_2026_03": {
        "name": "云南电网代理购电 2026-03",
        "peak": 0.640988, "flat": 0.496552, "valley": 0.352118,
        "tiers": HOUR_TIER_YN, "ratio_nominal": 3.0,
        "source": "云发改价格〔2026〕51 号；云南电网 2026 年 3 月代理购电价格表（1-10kV 两部制）",
        "region": "云南电网统调",
    },
    "bs_2026_10": {
        "name": "保山电力龙陵 2026-10",
        "peak": 0.400621, "flat": 0.326882, "valley": 0.253553,
        "tiers": HOUR_TIER_YN, "ratio_nominal": 3.0,
        "source": "云南保山电力股份有限公司 2026 年 10 月代理购电价格公示（1-10kV 两部制）",
        "region": "地方电网",
    },
}


def schedule(key="yn_2026_03"):
    if key not in SCHEDULES:
        raise KeyError(f"未知价目 {key}，可选：{', '.join(SCHEDULES)}")
    return dict(SCHEDULES[key], key=key)


def effective_ratio(s):
    """实际到手的峰谷比：名义 3:1，因输配与基金不浮动而收窄"""
    return s["peak"] / s["valley"]


def hourly_loss_price(s, load=None):
    """逐时损耗加权电价。没有时分档位的示意价退回三档函数"""
    if not s.get("tiers"):
        return loss_price(s["flat"], s["peak"] / s["valley"])
    ld = HOUR_LOAD if load is None else load
    num = den = 0.0
    for h in range(24):
        p = s[s["tiers"][h]]
        num += ld[h] ** 2 * p
        den += ld[h] ** 2
    return num / den if den else s["flat"]


def tier_energy(s, load=None):
    """各档电量与「电量×电价²」权重占比——说明损耗为什么往峰堆"""
    if not s.get("tiers"):
        return None
    ld = HOUR_LOAD if load is None else load
    e = {"peak": 0.0, "flat": 0.0, "valley": 0.0}
    w = {"peak": 0.0, "flat": 0.0, "valley": 0.0}
    for h in range(24):
        k = s["tiers"][h]
        e[k] += ld[h]
        w[k] += ld[h] ** 2 * s[k]
    te, tw = sum(e.values()), sum(w.values())
    return {k: {"hours": sum(1 for x in s["tiers"] if x == k),
                "energy_pct": e[k] / te * 100,
                "loss_pct": w[k] / tw * 100} for k in e}


def run_schedule(city, key="yn_2026_03", **kw):
    """用真实价目重算爬坡口径 LCC"""
    s = schedule(key)
    lp = hourly_loss_price(s)
    kw.setdefault("price", lp)
    r = _lcc.run_profile(city, **kw)
    r.update({"schedule": s, "loss_price": lp, "flat_price": s["flat"],
              "uplift": lp / s["flat"] - 1.0, "eff_ratio": effective_ratio(s),
              "tiers": tier_energy(s)})
    return r


def compare_schedules(city, keys=("schematic", "yn_2026_03", "bs_2026_10"), **kw):
    rows = []
    base = None
    for k in keys:
        r = run_schedule(city, key=k, **kw)
        if base is None:
            base = r
        rows.append({
            "key": k, "name": r["schedule"]["name"], "flat": r["flat_price"],
            "eff_ratio": r["eff_ratio"], "loss_price": r["loss_price"],
            "uplift": r["uplift"], "lcc": r["lcc"], "unit_cost": r["unit_cost"],
            "d_lcc": r["lcc"] - base["lcc"], "d_unit": r["unit_cost"] - base["unit_cost"],
        })
    return {"rows": rows, "base": base}
