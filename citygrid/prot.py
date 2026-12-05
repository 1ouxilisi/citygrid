# -*- coding: utf-8 -*-
"""继电保护定值的参数化计算（2.41.0）

G-05 原先是一张写死的表：主变差动 135.6A、速断 2711A、110kV 过流 520A——这些数
只对某一台变压器成立。换到上海（220kV 主变 240MVA、110kV 主变 3×50）立刻失效。

本模块把定值还原成公式，按算例参数算：
  额定电流  Ie = S / (√3 · U)
  CT 变比   按 1.2Ie 向上取标准档
  二次值    一次值 / CT 变比

口径说明：
  1 主变差动启动按 0.3Ie（躲过正常励磁涌流与不平衡电流的常用下限），
    实际整定须按变压器接线组别、CT 变比差与调压范围做平衡系数折算，本表只给基准值。
  2 速断按 6Ie（躲过低压侧最大三相短路时的穿越电流，须与上级差动配合复核）。
  3 过流按 1.3Ie 启动、1.5s 跳闸，与下级 10kV 出线 0.5s 级差 1.0s。
  4 10kV 馈线按单回负荷电流算，速断 4Ie、过流 1.5Ie，与站内主变后备保护配合。
"""
from __future__ import annotations

import math

U220 = 230.0       # 系统标称
U110 = 115.0
U10 = 10.5

CT_STD = [100, 150, 200, 300, 400, 600, 750, 800, 1000, 1200, 1500, 2000,
          2400, 3000, 4000, 5000, 6000, 8000, 10000, 12000, 15000]


def ie(mva, u):
    """额定电流（A）"""
    return mva * 1000.0 / (math.sqrt(3) * u)


def ct_ratio(i_rated):
    """CT 一次额定：按 1.2 倍额定电流向上取标准档"""
    need = i_rated * 1.2
    for x in CT_STD:
        if x >= need:
            return float(x)
    return CT_STD[-1]


def _row(name, primary, time_s, note, u_sec):
    ct = ct_ratio(u_sec)
    return {"name": name, "primary": primary, "ct": ct,
            "secondary": primary / ct if ct else 0.0, "time": time_s, "note": note}


def table(city):
    """返回定值表：220kV 主变、110kV 主变、10kV 馈线三层"""
    t220 = city.t220 if hasattr(city, "t220") else {}
    t110 = city.t110 if hasattr(city, "t110") else {}
    s220 = float(t220.get("mva", 180))
    s110 = float(t110.get("mva", 50))
    nper110 = int(t110.get("n_per", 2))
    per_feeder = float(getattr(city, "per_feeder_mw", 3.81))

    ie220 = ie(s220, U220)
    ie110_220 = ie(s220, U110)
    ie10_220 = ie(s220, U10)
    ie110 = ie(s110, U110)
    ie10 = ie(s110 * nper110, U10)
    ie_feeder = per_feeder * 1000.0 / (math.sqrt(3) * U10)

    rows = [
        _row("220kV 主变差动", round(0.3 * ie220, 1), "—",
             f"Ie={ie220:.0f}A，0.3Ie；二次基准 1A", ie220),
        _row("220kV 主变速断", round(6 * ie220, 0), "0",
             "6Ie，躲低压侧穿越", ie220),
        _row("主变 110kV 侧过流", round(1.3 * ie110_220, 0), "1.5s",
             f"Ie={ie110_220:.0f}A，1.3Ie", ie110_220),
        _row("110kV 主变差动", round(0.3 * ie110, 1), "—",
             f"Ie={ie110:.0f}A，0.3Ie", ie110),
        _row("110kV 主变速断", round(6 * ie110, 0), "0",
             "6Ie", ie110),
        _row(f"110kV 主变 10kV 侧过流（{nper110} 台并联）",
             round(1.3 * ie10, 0), "1.5s", f"Ie={ie10:.0f}A，1.3Ie", ie10),
        _row("10kV 馈线速断", round(4 * ie_feeder, 0), "0",
             f"单回 {per_feeder:.1f}MW，Ie={ie_feeder:.0f}A，4Ie", ie_feeder),
        _row("10kV 馈线过流", round(1.5 * ie_feeder, 0), "0.5s",
             "1.5Ie，与站内 1.5s 级差 1.0s", ie_feeder),
        _row("10kV 零序", 8.0, "0.3s", "小电阻 40A，取 20%，与接地变级差", 8.0),
    ]
    return {"rows": rows, "ie": {"220": ie220, "110": ie110_220, "10": ie10_220},
            "s220": s220, "s110": s110, "n_per": nper110,
            "per_feeder": per_feeder,
            "ik10": getattr(city, "ik10s", 0.0)}


def check(city):
    """定值灵敏度自检：速断保护范围与短路电流的关系（粗判）"""
    t = table(city)
    ik = t["ik10"] * 1000.0 if t["ik10"] else 0.0
    quick = t["rows"][6]["primary"]        # 10kV 馈线速断
    return {"ik10_a": ik, "quick_a": quick,
            "ratio": (ik / quick) if quick else None,
            "ok": quick < ik * 0.85 if ik else True}
