# -*- coding: utf-8 -*-
"""分区投资分摊与分区时序（2.25.0）

自 2.18.0 起一直挂着的问题：能不能「先建产业区、居住区缓建」，把投资按区切开、各自按时序投。

结论分两层，第二层是这个模块真正的价值：
  1. 能切开——但只有线网与配网可切，站本体不可切。
  2. 不可切的原因可以量化：分区自治要每区各配一座 220kV 站（各 2 台主变，N-1 要求），
     三区 6 台 180MVA = 1080MVA，容载比 3.38，超 GB/T 50293 的 3.0 上限。
     所以站必须共用、必须一次建成，分区时序只能延后配网。

分摊口径要说清：配网按负荷比例归属是「账面归属」，物理上母线、通道、环网都是共用的。
"""

from . import lcc

ZONE_NAME = {"ind": "东部产业区", "com": "中部商业区", "res": "西部居住区"}
ZONE_ORDER = ("ind", "com", "res")

# 分区投产年（相对基准年的年数）：产业区必须先行（数据中心 107MW），商业区次之，居住区最后
DEFAULT_YEARS = {"ind": 0, "com": 2, "res": 5}

# 220kV 容载比上限（GB/T 50293）
R220_MAX = 3.0


def shares(city):
    """分区负荷份额：按「面积 × 负荷密度」归一化，与 econcurve.zonal 同源"""
    ds = city.c.get("districts") or []
    raw = [float(d.get("area_km2", 0)) * float(d.get("density", 0)) for d in ds]
    s = sum(raw)
    if not s:
        return []
    return [{
        "name": d.get("name") or ZONE_NAME.get(d.get("type"), ""),
        "type": d.get("type", ""),
        "area_km2": float(d.get("area_km2", 0)),
        "density": float(d.get("density", 0)),
        "load": city.load * r / s,
        "share": r / s,
    } for d, r in zip(ds, raw)]


def split(city):
    """投资三层：站本体（不可分）、220kV 进出线（不可分）、线网与配网（可按区归属）"""
    line220 = city.n220 * float(city.c.get("line_cost_220_wan", 5000))
    net = city.inv - city.st_all - line220
    sh = shares(city)
    rows = []
    for z in sh:
        rows.append({
            **z,
            "network": net * z["share"],
            "shared": (city.st_all + line220) * z["share"],
            "total": city.inv * z["share"],
        })
    return {
        "station": city.st_all,
        "line220": line220,
        "shared": city.st_all + line220,
        "network": net,
        "shared_pct": (city.st_all + line220) / city.inv * 100,
        "rows": rows,
        "total": city.inv,
    }


def sequence(city, years=None, rate=None):
    """分区时序的资金时间价值：站与 220kV 线一次建，配网跟着各分区投产年走"""
    y = dict(DEFAULT_YEARS)
    y.update(years or {})
    r = lcc.DEFAULTS["rate"] if rate is None else rate
    sp = split(city)

    pv = sp["shared"]
    rows = []
    for z in sp["rows"]:
        n = y.get(z["type"], 0)
        disc = 1.0 / (1 + r) ** n
        pv_z = z["network"] * disc
        pv += pv_z
        rows.append({**z, "year_offset": n, "disc": disc, "pv": pv_z,
                     "deferred": z["network"] - pv_z})

    base = sp["total"]
    return {
        "rate": r, "years": y,
        "rows": rows,
        "shared_pv": sp["shared"],
        "pv_base": base,
        "pv_seq": pv,
        "save": base - pv,
        "save_pct": (base - pv) / base * 100,
        "shared": sp["shared"],
        "network": sp["network"],
        "share_pct": sp["shared_pct"],
    }


def autonomy(city):
    """分区自治（每区各建一座 220kV 站）的代价——用来说明站为什么不可分"""
    sh = shares(city)
    n = len(sh)
    per = city.n_per_station * city.t220["mva"]
    cap = n * per
    ratio = cap / city.load
    line220 = float(city.c.get("line_cost_220_wan", 5000))
    d_n = n - city.n220
    d_inv = d_n * (city.st_cost + line220)
    return {
        "zones": n, "cap": cap, "per_zone": per, "ratio": ratio,
        "limit": R220_MAX, "ok": ratio <= R220_MAX,
        "d_n": d_n, "d_inv": d_inv,
        "d_pct": d_inv / city.inv * 100,
        "base_ratio": city.r220,
        # 每区自己的容载比：站不能互带，N-1 只能靠自身两台主变
        "zone_ratio": [{"name": z["name"], "load": z["load"], "ratio": per / z["load"],
                        "ok": per / z["load"] <= R220_MAX} for z in sh],
    }


def summary(city, years=None, rate=None):
    """文本摘要，供 CLI 直接打印"""
    s = sequence(city, years=years, rate=rate)
    a = autonomy(city)
    out = [f"折现率 {s['rate']*100:.1f}%，不可分部分 {s['shared']:,.0f} 万（占 {s['share_pct']:.1f}%），"
           f"可分区配网 {s['network']:,.0f} 万"]
    out.append(f"{'分区':<10}{'负荷MW':>10}{'份额':>8}{'配网投资':>12}{'投产年':>8}{'折现':>8}{'现值':>12}")
    for x in s["rows"]:
        out.append(f"{x['name']:<10}{x['load']:>10.1f}{x['share']*100:>7.1f}%"
                   f"{x['network']:>10,.0f} 万{2026 + x['year_offset']:>8}"
                   f"{x['disc']:>8.4f}{x['pv']:>10,.0f} 万")
    out.append(f"\n一次投现值 {s['pv_base']:,.0f} 万；分区时序现值 {s['pv_seq']:,.0f} 万；"
               f"省 {s['save']:,.0f} 万（{s['save_pct']:.1f}%）")
    out.append(f"分区自治：{a['zones']} 区 × {a['per_zone']:.0f}MVA = {a['cap']:.0f}MVA，"
               f"容载比 {a['ratio']:.2f}（上限 {a['limit']:.1f}）"
               f"{'，合规' if a['ok'] else '，超限不可行'}；投资增 {a['d_inv']:,.0f} 万"
               f"（+{a['d_pct']:.1f}%）")
    return "\n".join(out)
