# -*- coding: utf-8 -*-
"""dist — 10kV 配网层配置：出线回数、无功补偿、电容电流、接地方式、终端套数。

1.8.0 及以前只算到 110kV 站：几座站、多大容量、多少投资。但配网规划真正要回答的是
"多少回出线、补多少无功、中性点怎么接地、装多少套终端"——这些在方案里一直是手算的，
本模块把它们变成可复算的函数，参数口径与《10kV 配电网网格化规划》《10kV 中性点接地与
无功补偿配置》《配电自动化与通信系统》三册一致。
"""

import math

PF0 = 0.88          # 自然功率因数（城市综合负荷）
PF1 = 0.95          # 补偿目标
MVA_PER_FEEDER = 4.0    # 单回 10kV 电缆按 4.0MVA 负载配置（额定 7.3MVA，负载率 55%）
I_CABLE = 1.10      # YJV22-3×240 单位电容电流 A/km
I_OH = 0.025        # JKLYJ-240 架空绝缘线 A/km
I_FAULT = 288.0     # 小电阻接地单相故障电流 A（R=20Ω）


def feeders(mw, mva_per=MVA_PER_FEEDER, pf=PF1):
    """10kV 出线回数：按单回负载向上取整，返回 (回数, 每回实际 MW)。"""
    per = mva_per * pf
    # 四舍五入而非一律上取整：84.03 回按 84 回配（每回 3.80MW，正好 4.0MVA），
    # 上取整会多出 1 回，全网多算 4MVA 容量与 1 座开闭所的分摊。
    n = max(1, math.floor(mw / per + 0.5))
    return n, mw / n


def reactive(mw, pf0=PF0, pf1=PF1, step=6.0, margin=1.0):
    """无功补偿容量：按 tanφ 差计算，再按单组容量向上取整（取整本身即含裕度）。

    返回 (配置容量 MVar, 理论需求 MVar, 组数)。
    """
    q = mw * (math.tan(math.acos(pf0)) - math.tan(math.acos(pf1)))
    q_cfg = q * margin
    n = math.ceil(q_cfg / step - 1e-9)
    return n * step, q, n


def cap_current(cable_km, overhead_km, extra=0.10,
                i_cable=I_CABLE, i_oh=I_OH):
    """10kV 单相接地电容电流 A。extra 为站内与配电室电缆段的附加比例。"""
    return (cable_km * i_cable + overhead_km * i_oh) * (1.0 + extra)


def grounding(ic, un_kv=10.0, i_fault=I_FAULT):
    """按电容电流判定中性点接地方式，并给出小电阻参数。

    判据（GB/T 50064-2014 3.1.3）：≤10A 不接地；10~150A 消弧线圈；>150A 小电阻。
    返回 dict：mode / r_ohm / i_fault / note。
    """
    if ic <= 10:
        mode, note = "不接地", "电容电流小，可不接地运行"
    elif ic <= 150:
        mode, note = "消弧线圈", "电容电流中等，消弧线圈可补偿；城市电缆网也可选小电阻"
    else:
        mode, note = "小电阻", "电容电流大，须经低电阻接地，故障电流由电阻决定"
    r = un_kv * 1000.0 / math.sqrt(3.0) / i_fault
    return {"mode": mode, "ic_a": ic, "r_ohm": r, "i_fault_a": i_fault, "note": note}


def groups(n_feeder, per_group=2.625, ring_ratio=0.85):
    """馈线组：每组 2~3 回（正常各带 55%，N-1 由组内互带至 110%）。

    84 回按每组 2.625 回 → 32 组；环网率 85% 即 71 回环网、13 回放射（产业区单辐射）。
    """
    n_group = max(1, int(round(n_feeder / per_group)))
    n_ring_f = int(round(n_feeder * ring_ratio))
    return {"group_n": n_group,
            "per_group": n_feeder / n_group,
            "ring_feeder_n": n_ring_f,
            "radial_feeder_n": n_feeder - n_ring_f}


def terminals(n_open, n_ring, n_feeder, n_xfmr, ftu_per=2):
    """配电自动化终端套数：DTU=开闭所+环网柜，FTU=回数×每回开关数，TTU=配变台数。"""
    dtu = n_open + n_ring
    ftu = n_feeder * ftu_per
    ttu = n_xfmr
    return {"dtu": dtu, "ftu": ftu, "ttu": ttu, "total": dtu + ftu + ttu}


def plan(mw, area_km2, cable_ratio=0.6, avg_cable_km=3.2, avg_oh_km=4.0,
         mw_per_xfmr=1.0, ring_per_open=7.5, feeder_per_open=3.5, **kw):
    """一站式配网配置：给定负荷与面积，返回出线、无功、接地、终端全套结果。

    默认系数取自 60km²/319MW 新城区实测标定；其他规模可覆盖。
    """
    n_feeder, per_f = feeders(mw, **{k: v for k, v in kw.items()
                                     if k in ("mva_per", "pf")})
    kv = {k: v for k, v in kw.items() if k not in ("mva_per", "pf")}
    q_cfg, q_need, n_group = reactive(mw, **{k: v for k, v in kv.items()
                                             if k in ("pf0", "pf1", "step", "margin")})
    # 每组 6MVar 分到 220kV 站（2 组/站）与 110kV 站（1 组/站）
    n_cable = int(math.floor(n_feeder * cable_ratio + 0.5))
    n_oh = n_feeder - n_cable
    ic = cap_current(n_cable * avg_cable_km, n_oh * avg_oh_km)
    g = grounding(ic)
    n_open = max(1, math.ceil(n_feeder / feeder_per_open - 1e-9))
    n_ring = int(round(n_open * ring_per_open))
    n_xfmr = max(1, math.ceil(mw / mw_per_xfmr - 1e-9))
    t = terminals(n_open, n_ring, n_feeder, n_xfmr)
    gs = groups(n_feeder, ring_ratio=kw.get("ring_ratio", 0.85))
    return {
        "feeder_n": n_feeder,
        "feeder_mw": per_f,
        "reactive_mvar": q_cfg,
        "reactive_need_mvar": q_need,
        "reactive_group": n_group,
        "cable_km": n_cable * avg_cable_km,
        "overhead_km": n_oh * avg_oh_km,
        "ic_a": ic,
        "grounding": g,
        "open_n": n_open,
        "ring_n": n_ring,
        "xfmr_n": n_xfmr,
        "group_n": gs["group_n"],
        "feeder_per_group": gs["per_group"],
        "ring_feeder_n": gs["ring_feeder_n"],
        "radial_feeder_n": gs["radial_feeder_n"],
        "terminals": t,
    }
