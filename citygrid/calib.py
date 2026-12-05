# -*- coding: utf-8 -*-
"""真实规划数据校准（0.8.0）

用公开规划文件披露的实际负荷与变电容量，反向校验生成器的推荐值，
输出站数、容量、容载比三组偏差，供修正默认参数使用。

数据口径：负荷为网供最大负荷（MW），容量为公用变电站主变容量之和（MVA）。
"""
import math


def recommend(load_mw, mva220=180.0, n_per=2, mva110=50.0,
              share110=1.0, mw_per_110=46.0):
    """按生成器现行公式给出推荐配置"""
    n220 = max(2, math.ceil(load_mw / ((n_per - 1) * mva220)))
    cap220 = n220 * n_per * mva220
    load110 = load_mw * share110
    n110 = max(2, math.ceil(load110 / mw_per_110))
    cap110 = n110 * 2 * mva110
    return {
        "n220": n220, "cap220": cap220, "r220": cap220 / load_mw,
        "n110": n110, "cap110": cap110, "r110": cap110 / load110,
        "load110": load110,
    }


def compare(real, **params):
    """real 需含：name、load_mw、n220、cap220、n110、cap110（可选 load110_mw）"""
    rec = recommend(real["load_mw"], **params)
    load110 = real.get("load110_mw", real["load_mw"])
    act = {
        "n220": real["n220"], "cap220": real["cap220"],
        "r220": real["cap220"] / real["load_mw"],
        "n110": real["n110"], "cap110": real["cap110"],
        "r110": real["cap110"] / load110,
        "load110": load110,
    }
    rows = []
    for key, label, unit in [
        ("n220", "220kV 站数", "座"),
        ("cap220", "220kV 容量", "MVA"),
        ("r220", "220kV 容载比", "—"),
        ("n110", "110kV 站数", "座"),
        ("cap110", "110kV 容量", "MVA"),
        ("r110", "110kV 容载比", "—"),
    ]:
        a, g = act[key], rec[key]
        dev = (g - a) / a * 100 if a else 0.0
        rows.append({
            "key": key, "label": label, "unit": unit,
            "real": a, "gen": g, "dev": dev,
            "flag": "偏高" if dev > 10 else ("偏低" if dev < -10 else "吻合"),
        })
    return {
        "name": real.get("name", ""), "load_mw": real["load_mw"],
        "rows": rows, "params": params,
    }


def diagnose(result):
    """按偏差给出参数修正建议"""
    d = {r["key"]: r["dev"] for r in result["rows"]}
    tips = []
    if d["n220"] > 10:
        tips.append("220kV 站数偏高：生成器固定每站 2 台，实际工程多用 2~3 台混合站型。"
                    "建议放开 n_per 上限，按负荷规模选 2 台或 3 台。")
    if d["n110"] > 10:
        tips.append("110kV 站数偏高：每站供荷 46MW 偏保守。实际工程按 N-1 单台带载 90%~95% 取值，"
                    "可上修至 48~49MW。")
    if d["r220"] > 10 or d["r110"] > 10:
        tips.append("容载比偏高：由站数偏多传导而来，修正站数后同步收敛。")
    if not tips:
        tips.append("各项偏差在 ±10% 以内，默认参数可用于同类城市。")
    return tips


def load_json(path):
    import json
    return json.load(open(path, encoding="utf-8"))
