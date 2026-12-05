# -*- coding: utf-8 -*-
"""混配站型的落地校核：短路这一关（2.35.0）

2.34.0 算出「6 座中 1 座升 2×63，936 万，容载比转合规」，但它只校了容载比。
主变容量一大，10kV 侧短路电流跟着大——这一关必须补。

单台主变 10kV 母线三相短路（分列运行，另一台停）：
    Z = Uk × U²/S + U²/S_sys
    I = U / (√3 × Z)

本项目 Uk=10.5%、U=10.5kV、S_sys=8000MVA：
    2×50  → 24.7 kA（模型给 24.65，吻合）
    2×63  → 30.7 kA（+24%）

25kA 开关柜装不下，得提到 31.5kA。该站 10kV 柜约 16 面，提级差价约 3 万元/面。
总结算 936 + 48 ≈ 984 万，仍比第 7 座省 7,000 万以上。
"""
from __future__ import annotations

import math

U10 = 10.5          # kV
UK = 0.105          # 110/10.5kV 双绕组 Uk
CABINETS = [25.0, 31.5, 40.0]   # kA 额定短路开断
CELL_PRICE = 15.0   # 万元/面，25kA 中置柜含保护
STEP_PRICE = 3.0    # 万元/面，25kA→31.5kA 差价
CELLS = 16          # 单座 110kV 站的 10kV 柜数（进线 2 + 母联 1 + PT 1 + 出线 12）


def ik(s_mva, sys_mva=8000.0, uk=UK, u=U10):
    """单台主变运行时 10kV 母线三相短路电流（kA）"""
    z = uk * u ** 2 / s_mva + u ** 2 / sys_mva
    return u / (math.sqrt(3) * z)


def cabinet(ik_ka):
    """需要的最低柜等级"""
    for c in CABINETS:
        if ik_ka <= c:
            return c
    return None


def upgrade(city, s_from=50.0, s_to=63.0):
    """升档后的短路校核与柜提级成本"""
    sys_mva = city.c.get("system_fault_mva", 8000.0)
    before = ik(s_from, sys_mva)
    after = ik(s_to, sys_mva)
    cb = cabinet(before)
    ca = cabinet(after)
    extra = 0.0 if ca is None or cb is None or ca <= cb else \
        (ca - cb) / 6.5 * STEP_PRICE * CELLS   # 每级约 6.5kA，按比例折
    return {"before": before, "after": after, "cab_before": cb, "cab_after": ca,
            "rise": after - before, "rise_pct": (after / before - 1) * 100,
            "cells": CELLS, "extra": extra, "over25": after > 25.0}


def summary(city, **kw):
    from . import mixst as M
    base = M.summary(city, **kw)
    b = base["best"]
    t = city.t110 if hasattr(city, "t110") else {}
    nper = t.get("n_per", 2)
    m0 = float(t.get("mva", 50.0))
    m1 = b["up"] / nper if b else m0
    up = upgrade(city, m0, m1)
    total_high = b["cost_high"] + up["extra"]
    return {"need": base["need"], "r": b["r"], "trafo_high": b["cost_high"],
            "trafo_low": b["cost_low"], "up": up,
            "total_low": b["cost_low"] + up["extra"], "total_high": total_high,
            "save_vs_7": base["st_cost"] - total_high,
            "r220": base["r220"]}
