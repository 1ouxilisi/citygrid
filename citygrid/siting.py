# -*- coding: utf-8 -*-
"""站址：2 座 220kV 是几何唯一解（2.31.0）

「站址与走廊受限，只能落 2 座」这句话在本包里被引用了六个版本，但从没量化过。
本模块把它算出来：按 220kV 站间距离要求穷举规划区所有点位，看第 3 座还有没有地方；
如果放宽站距硬塞一座，算它值不值。

几何事实：两站在同一横轴上、x 间距约 5.4km，规划区高 H，站取中线。
区内任一点到最近站的最大距离由四角决定：
  H = 5（算例几何）：4.64km
  H = 8（成果表述口径）：5.59km（四角落进 5km 之外）
所以「无处可落」在 12×5 的窄盒子里是严格成立的；放到 12×8，只剩四角，
而那四个角离负荷中心最远，正是最不该放站的地方。
"""
from __future__ import annotations

import math

R_MIN = 5.0          # 220kV 站间距离下限（km，城市中心区）
STEP = 0.25          # 穷举步长（km）
CAP3 = 22000.0       # 增设第 3 座 220kV 的投资（万元），与设计总说明一致
LOSS_LINE_PP = 2.5   # 线损中可归因于线路长度的百分点（总 5.8% 里约 2.5 属线路）


def stations(city, h=None):
    """两座 220kV 的位置（x 沿用成果口径的负荷分位点，y 取区域中线）"""
    from . import geo
    lay = geo.layout(city)
    H = float(h or city.c["height_km"])
    return [{"x": s["x"], "y": H * 0.5, "name": s["name"], "band": s["band"]}
            for s in lay["s220"]]


def _dist(a, b):
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


def _grid(city, h=None):
    W = float(city.c["width_km"])
    H = float(h or city.c["height_km"])
    nx, ny = int(round(W / STEP)) + 1, int(round(H / STEP)) + 1
    for i in range(nx):
        for j in range(ny):
            yield i * W / (nx - 1), j * H / (ny - 1)


def _bands(city):
    from . import geo
    return geo.layout(city)["bands"]


def _centers(city, h=None):
    H = float(h or city.c["height_km"])
    return [((b["x0"] + b["x1"]) / 2.0, 0.5 * H, b["load"], b["name"])
            for b in _bands(city)]


def avg_distance(city, pts, h=None):
    """负荷加权平均供电距离（km）：每个负荷中心到最近站，按负荷加权"""
    cs = _centers(city, h)
    tot = sum(c[2] for c in cs) or 1.0
    s = 0.0
    for x, y, load, _ in cs:
        d = min(math.hypot(x - p["x"], y - p["y"]) for p in pts)
        s += load * d
    return s / tot


def coverage(city, r_min=R_MIN, h=None):
    """穷举所有点位，看第 3 座的可选面积"""
    st = stations(city, h)
    W = float(city.c["width_km"])
    H = float(h or city.c["height_km"])
    n, total, best = 0, 0, (-1.0, None)
    for x, y in _grid(city, h):
        total += 1
        d = min(_dist({"x": x, "y": y}, s) for s in st)
        if d > best[0]:
            best = (d, (x, y))
        if d >= r_min:
            n += 1
    return {"n": n, "total": total, "area_km2": n * (W * H) / total,
            "ratio": n / total, "max_min_dist": best[0], "farthest": best[1],
            "r_min": r_min, "W": W, "H": H, "stations": st,
            "gap": _dist(st[0], st[1]) if len(st) > 1 else 0.0}


def third(city, r_min=3.5, h=None):
    """放宽到 r_min 后，使供电距离最小的第 3 座位置"""
    st = stations(city, h)
    base = avg_distance(city, st, h)
    best = (1e9, None)
    for x, y in _grid(city, h):
        if min(_dist({"x": x, "y": y}, s) for s in st) < r_min:
            continue
        d = avg_distance(city, st + [{"x": x, "y": y}], h)
        if d < best[0]:
            best = (d, (x, y))
    if best[1] is None:
        return None
    return {"x": best[1][0], "y": best[1][1], "dist3": best[0], "dist2": base,
            "gain": (base - best[0]) / base, "r_min": r_min, "inv": CAP3}


def tradeoff(city, rs=(5.0, 4.5, 4.0, 3.5, 3.0), h=None):
    """站距要求放宽：可行面积、供电距离改善、每 1% 改善的投资"""
    out = []
    for r in rs:
        cov = coverage(city, r, h)
        t = third(city, r, h) if cov["n"] else None
        out.append({"r_min": r, "area_km2": cov["area_km2"], "n": cov["n"],
                    "ratio": cov["ratio"],
                    "gain": t["gain"] if t else None,
                    "dist2": t["dist2"] if t else None,
                    "dist3": t["dist3"] if t else None,
                    "point": (t["x"], t["y"]) if t else None,
                    "cost_per_pct": (CAP3 / (t["gain"] * 100)) if t and t["gain"] > 1e-9 else None})
    return out


def loss_credit(city, gain, price=0.5, tmax=5600.0, years=20, rate=0.06, line_pp=LOSS_LINE_PP):
    """供电距离改善 gain（比例）带来的线损收益（年、现值，万元）"""
    e = city.load * tmax / 10.0                 # 亿 kWh
    d_pp = line_pp * gain                       # 线损下降的百分点
    year = e * 1e4 * d_pp / 100.0 * price / 1e4  # 万元/年
    pa = (1 - (1 + rate) ** -years) / rate
    return {"d_pp": d_pp, "year": year, "pv": year * pa, "pa": pa}


def summary(city, **kw):
    h = kw.get("h")
    cov = coverage(city, h=h)
    tq = tradeoff(city, h=h)
    need = next((r for r in tq if r["n"] > 0), None)          # 几何上第一个有地方的档
    real = next((r for r in tq if (r["gain"] or 0) > 0.01), None)  # 第一个真能改善的档
    eff = None
    if real:
        eff = loss_credit(city, real["gain"])
        eff.update({"inv": CAP3, "ratio": CAP3 / (eff["pv"] or 1),
                    "r_min": real["r_min"], "gain": real["gain"]})
    return {"coverage": cov, "tradeoff": tq, "need": need, "real": real, "eff": eff}
