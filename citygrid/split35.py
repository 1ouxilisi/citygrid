# -*- coding: utf-8 -*-
"""35kV 层能不能补容载比（2.40.0）

上海是 220/110/35/10/0.4 五级，前 39 个版本只有四级。上海方案（2.39.0）把 35kV
并进了 110kV 的承荷比例，一带而过。这一版把 35kV 单独拿出来算：

  上海那 43 座，如果真是「110kV + 35kV 合计」，容量够不够？
  差的那 0.020 容载比，用 35kV 站补，还是升主变，还是加 110kV 站？

三个问题的答案都不显然：

1 容量够不够——不够。43 座若拆成 n110 座 3×50 与 n35 座 2×31.5，
  总容量最多 43×150=6,450MVA（35kV 站更小），而 r=1.9 需 6,520MVA。
  只要掺进 35kV 站，总容量必然低于 6,450，缺口更大。这是算术，不是判断。

2 35kV 站为什么补不上——因为它单位容量造价高。35kV 站 2×31.5=63MVA 约 5,000 万，
  合 79 万元/MVA；110kV 站 3×50=150MVA 约 8,000 万，合 53 万元/MVA。
  小站更贵，还要多占一处站址。

3 三条路的排序——升主变最省（936~2,808 万、零征地），加 110kV 站次之（8,000 万、一处站址），
  加 35kV 站最贵（2×5,000 万、两处站址）。差距 5,000~7,000 万。
"""
from __future__ import annotations

LO, HI = 1.9, 2.1
M35 = 31.5          # 35kV 单台主变 MVA
N35_PER = 2         # 35kV 每站台数
C35 = 5000.0        # 万元/座（2×31.5MVA，含土建与间隔）


def _load110(city):
    return getattr(city, "load110", city.load)


def _base110(city):
    t = city.t110 if hasattr(city, "t110") else {}
    return t.get("n_per", 2) * t.get("mva", 50.0)


def split_rows(city, total=None):
    """固定总站数为 total，枚举 110kV 座数，看容量够不够"""
    total = total or getattr(city, "n110_built", None) or city.n110
    L = _load110(city)
    need = L * LO
    b110 = _base110(city)
    rows = []
    for n11 in range(max(2, total - 30), total + 1):
        n35 = total - n11
        cap = n11 * b110 + n35 * N35_PER * M35
        rows.append({"n110": n11, "n35": n35, "cap": cap,
                     "r": cap / L, "ok": LO <= cap / L <= HI,
                     "short": max(0.0, need - cap)})
    return {"total": total, "need": need, "rows": rows, "b110": b110}


def min_cap(city, total=None):
    """固定总站数时能拿到的最大容量（全部按 110kV 站型）"""
    s = split_rows(city, total)
    return max(r["cap"] for r in s["rows"])


def routes(city, **kw):
    """补容载比的三条路：升主变、加 110kV 站、加 35kV 站"""
    from . import mixst, landing
    L = _load110(city)
    need = L * LO
    M = mixst.summary(city, **kw)
    La = landing.summary(city, **kw)
    n = M["n"]
    b110 = _base110(city)

    # 1 升主变
    up_cap = M["best"]["gain"] if M["best"] else 0.0
    up_low = M["best"]["cost_low"] if M["best"] else 0.0
    up_high = (M["best"]["cost_high"] + La["up"]["extra"]) if M["best"] else 0.0

    # 2 加 110kV 站
    n110_new = 0
    while (n + n110_new) * b110 < need:
        n110_new += 1
    st110 = getattr(city, "st_cost_110", 8000.0)
    add110 = {"n": n110_new, "cap": n110_new * b110,
              "cost": n110_new * st110, "site": n110_new}

    # 3 加 35kV 站
    per35 = N35_PER * M35
    n35_new = 0
    while (n * b110 + n35_new * per35) < need:
        n35_new += 1
    add35 = {"n": n35_new, "cap": n35_new * per35,
             "cost": n35_new * C35, "site": n35_new}

    return {
        "need": need, "base_cap": n * b110, "base_r": n * b110 / L,
        "up": {"cap": up_cap, "cost_low": up_low, "cost_high": up_high, "site": 0},
        "add110": add110, "add35": add35,
        "rank": sorted([("升主变", up_high, 0), ("加 110kV 站", add110["cost"], add110["site"]),
                        ("加 35kV 站", add35["cost"], add35["site"])], key=lambda x: x[1]),
        "save_vs_110": add110["cost"] - up_high,
        "save_vs_35": add35["cost"] - up_high,
    }


def summary(city, **kw):
    from . import mixst
    M = mixst.summary(city, **kw)
    R = routes(city, **kw)
    s = split_rows(city)
    return {"mix": M, "routes": R, "split": s,
            "verdict": (f"同样补 {R['need'] - R['base_cap']:.0f}MVA：升主变 "
                        f"{R['up']['cost_low']:,.0f}~{R['up']['cost_high']:,.0f} 万、零征地；"
                        f"加 110kV 站 {R['add110']['cost']:,.0f} 万、{R['add110']['site']} 处站址；"
                        f"加 35kV 站 {R['add35']['cost']:,.0f} 万、{R['add35']['site']} 处站址")}
