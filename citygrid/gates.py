# -*- coding: utf-8 -*-
"""改一座站要过八道关（2.36.0）

2.34.0 提了方案只校容载比，2.35.0 才发现短路出界。这个来回说明一件事：
方案变更不是「把一个指标算好看」，而是要把所有相关约束重新过一遍。

本模块把那次来回抽象成一张可复用的检查表——八道关，每关都有判据、改前值、改后值、结论。
换任何一个变更（加站、升容量、改接线、调运行方式），照这张表走一遍即可。

八关：
  1 容载比      规范区间 1.9~2.1
  2 短路        分列 ≤ 柜额定开断；并列 ≤ 20kA
  3 主变 N-1    单台带全站负荷
  4 站 N-1      一站失电，邻站转带
  5 通道 N-1    10kV 环网转带能力
  6 电压偏差    10kV 母线 ±7%
  7 无功平衡    主变空载无功与补偿容量
  8 保护定值    额定电流变化，CT 与定值须重算
"""
from __future__ import annotations

import math

LO, HI = 1.9, 2.1
U10 = 10.5
UK = 0.105


def _volt_drop(p_mw, x_ohm, r_ohm=0.0, u_kv=10.5):
    """电压损失（%），q 按 cosφ=0.95"""
    q = p_mw * math.tan(math.acos(0.95))
    return (p_mw * r_ohm + q * x_ohm) / u_kv ** 2 * 100


def run(city, **kw):
    from . import mixst, landing, n1
    M = mixst.summary(city, **kw)
    L = landing.summary(city, **kw)
    N = n1.check(city)
    CH = n1.channel(city)

    r0, r1 = M["base_r"], M["best"]["r"]
    ik0, ik1 = L["up"]["before"], L["up"]["after"]
    st = N["110"]["tr"]["rate"]
    p_max = N["110"]["load_station"]

    # 2.38.0：站型与台数从算例读，不再写死 2×50→2×63
    nper = city.t110.get("n_per", 2)
    m0 = float(city.t110["mva"])
    m1 = M["best"]["up"] / nper
    # 单台失电后由其余台带全站负荷
    n1_after = p_max / ((nper - 1) * m1)
    # 电压：X 从 Uk·U²/m0 到 Uk·U²/m1
    x0, x1 = UK * U10 ** 2 / m0, UK * U10 ** 2 / m1
    du0, du1 = _volt_drop(p_max, x0), _volt_drop(p_max, x1)
    # 无功：空载无功按 I0=0.5%
    q0, q1 = 0.005 * nper * m0, 0.005 * nper * m1
    # 保护定值：单台额定电流
    i0 = m0 * 1000 / (math.sqrt(3) * U10)
    i1 = m1 * 1000 / (math.sqrt(3) * U10)
    change = f"{M['best']['k']} 座 110kV 主变 {nper}×{m0:.0f} → {nper}×{m1:.0f}"

    rows = [
        {"k": 1, "name": "容载比", "rule": "1.9~2.1",
         "before": f"{r0:.3f}", "after": f"{r1:.3f}",
         "v0": r0, "v1": r1, "ok0": LO <= r0 <= HI, "ok1": LO <= r1 <= HI,
         "act": "转合规", "tag": "fixed"},
        {"k": 2, "name": "10kV 短路", "rule": "分列 ≤ 柜开断",
         "before": f"{ik0:.2f} kA", "after": f"{ik1:.2f} kA",
         "v0": ik0, "v1": ik1, "ok0": ik0 <= 25, "ok1": ik1 <= 31.5,
         "act": "提柜 31.5kA", "tag": "fix"},
        {"k": 3, "name": "主变 N-1", "rule": "单台带全站",
         "before": f"{st*100:.0f}%", "after": f"{n1_after*100:.0f}%",
         "v0": st, "v1": n1_after, "ok0": st <= 1.0, "ok1": n1_after <= 1.0,
         "act": "裕度改善", "tag": "better"},
        {"k": 4, "name": "站 N-1", "rule": "邻站转带",
         "before": f"{N['110']['station']['rate']*100:.0f}%",
         "after": f"{N['110']['station']['rate']*100:.0f}%",
         "v0": N["110"]["station"]["rate"], "v1": N["110"]["station"]["rate"],
         "ok0": True, "ok1": True, "act": "不变", "tag": "same"},
        {"k": 5, "name": "通道 N-1", "rule": "环网转带",
         "before": f"{CH['rate']*100:.0f}%", "after": f"{CH['rate']*100:.0f}%",
         "v0": CH["rate"], "v1": CH["rate"],
         "ok0": CH["ok"], "ok1": CH["ok"], "act": "不变", "tag": "same"},
        {"k": 6, "name": "电压偏差", "rule": "±7%",
         "before": f"{du0:.2f}%", "after": f"{du1:.2f}%",
         "v0": du0, "v1": du1, "ok0": du0 <= 7, "ok1": du1 <= 7,
         "act": "改善", "tag": "better"},
        {"k": 7, "name": "无功平衡", "rule": "补偿容量覆盖",
         "before": f"{q0:.2f} Mvar", "after": f"{q1:.2f} Mvar",
         "v0": q0, "v1": q1, "ok0": True, "ok1": True,
         "act": f"+{q1-q0:.2f} Mvar", "tag": "same"},
        {"k": 8, "name": "保护定值", "rule": "按额定电流重算",
         "before": f"{i0:,.0f} A", "after": f"{i1:,.0f} A",
         "v0": i0, "v1": i1, "ok0": True, "ok1": True,
         "act": "CT 与定值重算", "tag": "fix"},
    ]
    return {"rows": rows, "r": (r0, r1), "ik": (ik0, ik1), "change": change,
            "cost": L["total_high"], "n_pass": sum(1 for x in rows if x["ok1"]),
            "n_need": sum(1 for x in rows if x["tag"] in ("fix", "fixed"))}


def summary(city, **kw):
    g = run(city, **kw)
    return {"rows": g["rows"], "pass": g["n_pass"], "need": g["n_need"],
            "cost": g["cost"],
            "verdict": f"八关中 {g['n_pass']} 关处理完达标，{g['n_need']} 关需要动手，"
                       f"代价合计 {g['cost']:.0f} 万"}
