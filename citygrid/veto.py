# -*- coding: utf-8 -*-
"""不该花的钱：六笔追加投入的统一结算（2.32.0）

2.27 到 2.31 五个版本各自证明了一件事「这么花钱不划算」，但它们散在五份文档里。
本模块把它们并到一张表：投入、收益、倍数、以及「要什么条件才成立」。

统一口径：
  投入 = 追加的静态投资（万元，含建设期利息口径与各版一致）
  收益 = 可省下的停电损失现值，或站址一条里的线损收益现值（万元）
  倍数 = 投入 / 收益，大于 1 就是亏

两条真正的门槛：
  1. 规模门槛：投入超过全场停电损失总额（7,668 万）的，无论产电比取多少都不成立——
     因为收益的天花板就是「电全停、一分钱不发」的全部损失。
  2. 价格门槛：要翻本，加权产电比得涨到 倍数 × 37.8 元/kWh。
"""
from __future__ import annotations


def items(city, **kw):
    """六笔追加投入的结算表"""
    from . import zrel, siting
    K = zrel.ceiling(city)
    S = siting.summary(city)
    out = []
    for r in K["rows"]:
        out.append({"name": r["name"], "saidi": r["saidi"], "inv": float(r["inv"]),
                    "ben": float(r["save_out"]), "ratio": float(r["ratio"]),
                    "src": "2.28.0", "kind": "可靠率提档"})
    e = S.get("eff")
    if e:
        out.append({"name": "第 3 座 220kV", "saidi": None, "inv": float(e["inv"]),
                    "ben": float(e["pv"]), "ratio": float(e["ratio"]),
                    "src": "2.31.0", "kind": "站址与容载比"})
    for r in out:
        r["over"] = r["inv"] > K["base_out"]
        r["voell_need"] = K["voell"] * r["ratio"]
    out.sort(key=lambda x: -x["ratio"])
    return {"rows": out, "base_out": float(K["base_out"]),
            "voell": float(K["voell"]), "n": len(out)}


def stats(city, **kw):
    it = items(city, **kw)
    rs = [r["ratio"] for r in it["rows"]]
    return {"min": min(rs), "max": max(rs),
            "mean": sum(rs) / len(rs),
            "all_over_4": all(r > 4.0 for r in rs),
            "over_total": sum(1 for r in it["rows"] if r["over"]),
            "inv_sum": sum(r["inv"] for r in it["rows"]),
            "ben_sum": sum(r["ben"] for r in it["rows"]),
            "voell_min": min(r["voell_need"] for r in it["rows"])}


def breakeven(city, **kw):
    """把倍数翻到 1 需要什么：产电比翻几倍，或损失放大几倍"""
    return {"voell": stats(city, **kw)["voell_min"], "base": items(city, **kw)["voell"]}
