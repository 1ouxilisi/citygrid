# -*- coding: utf-8 -*-
"""换个城市跑一遍：工具通用性的实测（2.38.0）

前面 36 个版本都围着同一座 60km² 的新城转。一套规划工具如果不能换城市，
它就不是工具，是一个算例的说明书。

本模块拿上海市北供电区的真实公开数据（390km²、5,706MW、43 座 110kV）
建第二个算例，全程只用 citygrid 自己的命令行，看三件事：
  1 负荷算得准不准（参数化是否失真）
  2 结论同不同构（同一套规则会不会给出同一类判断）
  3 哪里跑不动（哪些假设是写死的）

反推出来的三个真实参数：
  share_110 = 0.60      上海 220kV 直降 35kV/10kV 占比大，110kV 只承担六成负荷
  n_per     = 3         110kV 站型 3×50=150MVA，不是新城的 2×50=100MVA
  mw_per_110= 79.8      每站供荷，由 43 座与 3,431MW 反算

这三个数不是拍的：43 × 150 = 6,450MVA，6,450 / 1.9 = 3,395MW，
3,395 / 5,719 = 59.4% —— 与 0.60 的假设互为印证。
"""
from __future__ import annotations


def _row(name, a, b, unit="", note=""):
    ratio = (b / a) if a else None
    return {"name": name, "newtown": a, "shanghai": b, "unit": unit,
            "ratio": ratio, "note": note}


def compare(a, b, **kw):
    """两个算例并排：规模、判据、结论、代价"""
    from . import zrel, mixst, landing, veto

    za, zb = zrel.compare(a, **kw), zrel.compare(b, **kw)
    ma, mb = mixst.summary(a, **kw), mixst.summary(b, **kw)
    la, lb = landing.summary(a, **kw), landing.summary(b, **kw)
    va, vb = veto.items(a, **kw), veto.items(b, **kw)

    rows = [
        _row("规划面积", a.c["area_km2"], b.c["area_km2"], "km²"),
        _row("最大负荷", a.load, b.load, "MW"),
        _row("负荷密度", a.den, b.den, "MW/km²"),
        _row("220kV 座数", a.n220, b.n220, "座"),
        _row("110kV 座数", a.n110, b.n110, "座"),
        _row("110kV 单站容量", a.cap110 / max(1, a.n110), b.cap110 / max(1, b.n110), "MVA"),
        _row("110kV 容载比", a.r110, b.r110, ""),
        _row("静态投资", a.inv / 1e4, b.inv / 1e4, "亿元"),
        _row("52min 损失现值", za["uniform"]["pv_out"], zb["uniform"]["pv_out"], "万元"),
    ]

    return {
        "rows": rows,
        "newtown": {"zrel": za, "mixst": ma, "landing": la, "veto": va},
        "shanghai": {"zrel": zb, "mixst": mb, "landing": lb, "veto": vb},
        "same_shape": {
            "r_under": (ma["base_r"], mb["base_r"]),
            "k_up": (ma["best"]["k"], mb["best"]["k"]),
            "cost": (ma["best"]["cost_high"], mb["best"]["cost_high"]),
            "ik": (la["up"]["after"], lb["up"]["after"]),
        },
    }


def ratios(v):
    """六笔追加投入的倍数：从高到低"""
    out = []
    for r in v["rows"]:
        out.append({"name": r["name"], "ratio": r.get("ratio") or 0.0,
                    "inv": r.get("inv") or 0.0, "save": r.get("save_out") or 0.0})
    out.sort(key=lambda d: -d["ratio"])
    return out


def verdict(c):
    a, b = c["newtown"], c["shanghai"]
    ra, rb = ratios(a["veto"]), ratios(b["veto"])
    return {
        "load_x": c["rows"][1]["ratio"],
        "r_diff": (a["mixst"]["base_r"], b["mixst"]["base_r"]),
        "cost_x": b["mixst"]["best"]["cost_high"] / max(1e-9, a["mixst"]["best"]["cost_high"]),
        "ratio_lo": (ra[-1]["ratio"], rb[-1]["ratio"]),
        "ratio_hi": (ra[0]["ratio"], rb[0]["ratio"]),
        "all_over": (all(r["ratio"] > 1 for r in ra), all(r["ratio"] > 1 for r in rb)),
    }
