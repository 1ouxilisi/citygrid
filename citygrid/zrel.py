# -*- coding: utf-8 -*-
"""分区可靠性：不同分区定不同 SAIDI（2.28.0）

2.18.0 已经把产电比按区分开了（居民 10、商业 30、产业 70 元/kWh），但可靠性目标仍是全城一个数——
52min。产电比差 7 倍，目标却一样，这本身就是不经济的。

本模块放开这个约束：每个分区在九档配置里各选各的，再合成全城的等效 SAIDI。

两个必须说清的口径：
  1. 投资增量按负荷份额线性分摊到区。这是**下限**——局部改造规模小、单位造价高于全城同步改造，
     实际会比算出来的贵。
  2. 等效 SAIDI 按电量加权，不是按用户数。SAIDI 的定义是用户平均，严格该用户加权；
     这里缺用户数分布，用量代替，属近似。
"""
from __future__ import annotations

from . import econcurve as _ec
from . import lcc as _lcc

ZONE_NAME = {"ind": "东部产业区", "com": "中部商业区", "res": "西部居住区"}


def _zones(city, voell_by_type=None):
    table = dict(_ec.DEFAULT_VOELL_BY_TYPE)
    table.update(voell_by_type or {})
    ds = city.c.get("districts") or []
    raw = [float(d.get("area_km2", 0)) * float(d.get("density", 0)) for d in ds]
    s = sum(raw) or 1.0
    out = []
    for d, r in zip(ds, raw):
        t = d.get("type", "")
        out.append({
            "name": d.get("name") or ZONE_NAME.get(t, ""), "type": t,
            "load": city.load * r / s, "share": r / s,
            "voell": table.get(t, _ec.DEFAULT_VOELL),
        })
    return out


SCALE_BASE_N = 6.0      # 九档投资增量的基准站数（新城本期 6 座）


def _scale(city):
    """可靠性改造投资随 110kV 站数缩放：改造对象是站，不是负荷"""
    n = getattr(city, "n110_built", None) or city.n110
    return n / SCALE_BASE_N


def _levels(city):
    """存量城区（reliability_up_only）只能提档，不能拆掉已建自动化"""
    if city.c.get("reliability_up_only"):
        return [l for l in _ec.LEVELS if l[2] >= 0]
    return _ec.LEVELS


def _zone_cost(city, z, saidi, d_inv, p=None, **kw):
    """单区单档：投资增量（按份额分摊）× (1+建设期利息) + 停电损失现值"""
    p = dict(_lcc.DEFAULTS) if p is None else p
    e_year = z["load"] * p["tmax"] / 10.0          # 亿 kWh
    c_out = e_year * saidi / (365 * 24 * 60) * z["voell"]   # 万元/年
    pa = _lcc._pa(p["rate"], p["years"])
    inv = d_inv * _scale(city) * z["share"] * (1 + p["build_rate"])
    return {"inv": inv, "c_out": c_out, "pv_out": c_out * pa, "total": inv + c_out * pa}


def best(city, levels=None, **kw):
    """每个分区各自枚举九档，取本区总成本最低的一档"""
    lv = levels or _levels(city)
    p = dict(_lcc.DEFAULTS)
    p.update({k: v for k, v in kw.items() if v is not None})
    rows = []
    for z in _zones(city):
        cand = []
        for name, saidi, d_inv, note in lv:
            r = _zone_cost(city, z, saidi, d_inv, p=p)
            r.update({"name": name, "saidi": saidi, "d_inv": d_inv, "note": note})
            cand.append(r)
        pick = min(cand, key=lambda x: x["total"])
        rows.append({**z, "pick": pick, "cand": cand})
    return rows


def mix(city, targets=None, **kw):
    """给定各区 SAIDI 目标，算混合方案

    targets: {"ind": 18, "com": 47, "res": 52}，缺省用各区和最优
    """
    lv = {l[1]: l for l in _levels(city)}
    rows = best(city, **kw)
    if targets:
        out = []
        for r in rows:
            s = targets.get(r["type"])
            if s is None:
                out.append(r)
                continue
            name, saidi, d_inv, note = lv[s]
            c = _zone_cost(city, r, saidi, d_inv,
                           p=dict(_lcc.DEFAULTS))
            c.update({"name": name, "saidi": saidi, "d_inv": d_inv, "note": note})
            out.append({**r, "pick": c})
        rows = out
    e_all = sum(r["load"] for r in rows)
    inv = sum(r["pick"]["inv"] for r in rows)
    pv_out = sum(r["pick"]["pv_out"] for r in rows)
    saidi_eq = sum(r["load"] * r["pick"]["saidi"] for r in rows) / e_all
    return {
        "rows": rows, "inv": inv, "pv_out": pv_out, "total": inv + pv_out,
        "saidi_eq": saidi_eq,
        "reliability": 1 - saidi_eq / (365 * 24 * 60),
    }


def uniform(city, saidi=52.0, **kw):
    """全城统一一档（用于对比），投资按全城口径不摊"""
    lv = {l[1]: l for l in _levels(city)}
    if saidi not in lv:
        raise KeyError(f"档位不存在：{saidi}，可选 {sorted(lv)}")
    name, s, d_inv, note = lv[saidi]
    p = dict(_lcc.DEFAULTS)
    p.update({k: v for k, v in kw.items() if v is not None})
    r = _ec.point(city, s, d_inv * _scale(city), voell=_weighted_voell(city),
                  rate=p["rate"], years=p["years"], tmax=p["tmax"], build_rate=p["build_rate"])
    return {"name": name, "saidi": s, "d_inv": d_inv, "inv": r["total"] - r["pv_out"],
            "pv_out": r["pv_out"], "total": r["total"]}


def _weighted_voell(city, voell_by_type=None):
    zs = _zones(city, voell_by_type)
    e = sum(z["load"] for z in zs) or 1.0
    return sum(z["load"] * z["voell"] for z in zs) / e


def compare(city, uniform_saidi=52.0, **kw):
    u = uniform(city, uniform_saidi, **kw)
    m = mix(city, **kw)
    return {"uniform": u, "mixed": m, "save": u["total"] - m["total"],
            "d_inv": m["inv"] - u["inv"], "d_out": m["pv_out"] - u["pv_out"]}


def summary(city, **kw):
    r = compare(city, **kw)
    out = [f"{'分区':<10}{'负荷MW':>9}{'产电比':>8}{'最优档':<14}{'SAIDI':>7}{'投资增量':>10}{'损失现值':>11}"]
    for z in r["mixed"]["rows"]:
        k = z["pick"]
        out.append(f"{z['name']:<10}{z['load']:>9.1f}{z['voell']:>8.0f}{k['name']:<14}"
                   f"{k['saidi']:>7}{k['inv']:>10,.0f}{k['pv_out']:>11,.0f}")
    m, u = r["mixed"], r["uniform"]
    out.append(f"\n全城统一 {u['saidi']:.0f}min：投资增量 {u['inv']:,.0f} 万、损失现值 {u['pv_out']:,.0f} 万、"
               f"合计 {u['total']:,.0f} 万")
    out.append(f"分区定档：等效 {m['saidi_eq']:.1f}min（可靠率 {m['reliability']*100:.4f}%）、"
               f"投资增量 {m['inv']:,.0f} 万、损失现值 {m['pv_out']:,.0f} 万、合计 {m['total']:,.0f} 万")
    out.append(f"差：投资 {r['d_inv']:+,.0f} 万、损失 {r['d_out']:+,.0f} 万、合计省 {r['save']:,.0f} 万")
    return "\n".join(out)


def marginal(levels=None):
    """档位间的边际成本：升一档每少 1min 停电要花多少，降一档每多 1min 能省多少（万元/min）"""
    lv = levels or _ec.LEVELS
    rows = []
    for i in range(len(lv) - 1):
        n1, s1, d1, _ = lv[i]
        n2, s2, d2, _ = lv[i + 1]
        rows.append({
            "from": n2, "to": n1, "d_saidi": s1 - s2,
            "d_inv": d1 - d2,
            "per_min": (d1 - d2) / (s2 - s1) if s2 != s1 else 0.0,
            "up": d1 > d2,
        })
    return rows


def equal(city, target=52.0, tol=2.0, **kw):
    """在「等效 SAIDI 不劣于 target」的约束下，枚举所有分区组合找最省的一个

    这是分区定档唯一站得住的问法：不是「各区随便选」，而是「全城可靠率不许降，能不能把钱挪到该花的地方」。
    """
    p = dict(_lcc.DEFAULTS)
    p.update({k: v for k, v in kw.items() if v is not None})
    zs = _zones(city)
    lv = _levels(city)
    e_tot = sum(z["load"] for z in zs)
    best = None
    feas = 0
    import itertools
    for combo in itertools.product(range(len(lv)), repeat=len(zs)):
        s_eq = sum(z["load"] * lv[c][1] for z, c in zip(zs, combo)) / e_tot
        if s_eq > target + 1e-9:
            continue
        feas += 1
        inv = sum(lv[c][2] * z["share"] * (1 + p["build_rate"]) for z, c in zip(zs, combo))
        out = sum(_zone_cost(city, z, lv[c][1], 0, p=p)["pv_out"] for z, c in zip(zs, combo))
        tot = inv + out
        if best is None or tot < best["total"]:
            best = {"combo": combo, "saidi_eq": s_eq, "inv": inv, "pv_out": out, "total": tot,
                    "rows": [{"name": z["name"], "type": z["type"], "load": z["load"],
                              "level": lv[c][0], "saidi": lv[c][1], "d_inv": lv[c][2]}
                             for z, c in zip(zs, combo)]}
    best["feasible"] = feas
    best["uniform52"] = _ec.point(city, 52.0, 0, voell=_weighted_voell(city),
                                  rate=p["rate"], years=p["years"], tmax=p["tmax"],
                                  build_rate=p["build_rate"])["total"]
    best["save"] = best["uniform52"] - best["total"]
    return best


def ceiling(city, **kw):
    """「拿钱换可靠性」的天花板：提一档要花多少，全城停电损失总共才多少

    只要某档的投资增量超过全场停电损失的现值，那么无论产电比取多高，这一档都不划算——
    因为损失再大也大不过「全损失」。
    """
    p = dict(_lcc.DEFAULTS)
    p.update({k: v for k, v in kw.items() if v is not None})
    v = _weighted_voell(city)
    base = _ec.point(city, 52.0, 0, voell=v, rate=p["rate"], years=p["years"],
                     tmax=p["tmax"], build_rate=p["build_rate"])
    rows = []
    for name, saidi, d_inv, _note in _levels(city):
        if d_inv <= 0:
            continue
        r = _ec.point(city, saidi, d_inv * _scale(city), voell=v, rate=p["rate"], years=p["years"],
                      tmax=p["tmax"], build_rate=p["build_rate"])
        di = d_inv * _scale(city)
        rows.append({
            "name": name, "saidi": saidi, "d_inv": di,
            "inv": di * (1 + p["build_rate"]),
            "save_out": base["pv_out"] - r["pv_out"],
            "ratio": di * (1 + p["build_rate"]) / max(base["pv_out"] - r["pv_out"], 1e-9),
            "impossible": di * (1 + p["build_rate"]) > base["pv_out"],
        })
    return {"base_out": base["pv_out"], "voell": v, "rows": rows}
