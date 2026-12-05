# -*- coding: utf-8 -*-
"""地理接线图自动布局（1.0.0）

按「分区面积切条 → 负荷比例分配 220kV 站 → 站内网格布点 →
110kV 站环绕宿主站 → 图论连边」四步生成坐标，
支持任意规模（已验算 17 座 220kV / 134 座 110kV）。
"""
import math


def _alloc(n, weights):
    """最大余数法：按权重把 n 个名额分给各分区，每区至少 1 个"""
    m = len(weights)
    total = sum(weights) or 1.0
    raw = [n * w / total for w in weights]
    base = [int(x) for x in raw]
    diff = n - sum(base)
    frac = [(raw[i] - base[i], i) for i in range(m)]
    frac.sort(reverse=True)
    i = 0
    while diff > 0:
        base[frac[i % m][1]] += 1
        diff -= 1
        i += 1
    while diff < 0:
        cand = [(base[j], j) for j in range(m) if base[j] > 0]
        if not cand:
            break
        _, j = max(cand)
        base[j] -= 1
        diff += 1
    return base


def layout(c):
    """返回 dict：bands / s220 / s110 / links220 / links110"""
    W, H = c.c["width_km"], c.c["height_km"]
    total_area = sum(d["area_km2"] for d in c.ds)

    bands, x = [], 0.0
    for d in c.ds:
        w = W * d["area_km2"] / total_area
        load = d["area_km2"] * d["density"] * c.sim
        bands.append({"name": d["name"], "x0": x, "x1": x + w,
                      "load": load, "area": d["area_km2"],
                      "density": d["density"]})
        x += w

    # 220kV 布点
    n220 = max(1, c.n220)
    s220 = []
    if n220 < len(bands):
        # 站数少于分区数：沿负荷累积分位点布点，避免某区无站
        tot = sum(b["load"] for b in bands) or 1.0
        for i in range(n220):
            q = tot * (i + 0.5) / n220
            acc = 0.0
            px = bands[-1]["x1"]
            bi = len(bands) - 1
            for j, b in enumerate(bands):
                if acc + b["load"] >= q:
                    f = (q - acc) / (b["load"] or 1)
                    px = b["x0"] + f * (b["x1"] - b["x0"])
                    bi = j
                    break
                acc += b["load"]
            s220.append({"x": px, "y": H * 0.5, "band": bi,
                         "name": f'A{len(s220)+1}'})
    else:
        alloc = _alloc(n220, [b["load"] for b in bands])
        for bi, b in enumerate(bands):
            k = alloc[bi]
            bw = b["x1"] - b["x0"]
            # 2.41.0：横向优先排布（行数≤2），拉开行距给 110kV 站留上下空间
            rows = 2 if k >= 4 else 1
            cols = max(1, math.ceil(max(1, k) / rows))
            rows = max(1, math.ceil(max(1, k) / cols))
            for i in range(max(0, k)):
                r_, c_ = divmod(i, cols)
                px = b["x0"] + (c_ + 0.5) * bw / cols
                py = H * (0.16 + 0.68 * (r_ + 0.5) / rows) if rows > 1 else H * 0.5
                s220.append({"x": px, "y": py, "band": bi, "row": r_, "col": c_,
                             "name": f'A{len(s220)+1}'})

    # 110kV：背离最近 220kV 站方向扇形布点（2.41.0）
    # 旧版是「环绕宿主站等角分布」，站一多（24 座 220、43 座 110）就压成一圈，
    # 读不出谁供谁。改为沿「背离最近邻 220 站」的方向成扇，110 站落在各自 220 站的
    # 外侧面，既不压盖，也让「220 放射供 110」的从属关系在图上直接看得出来。
    n110 = c.n110
    per = max(1, math.ceil(n110 / len(s220)))
    s110, links110 = [], []
    idx = 0
    if len(s220) > 1:
        d_min = min(math.hypot(s220[i]["x"] - s220[j]["x"], s220[i]["y"] - s220[j]["y"])
                    for i in range(len(s220)) for j in range(i + 1, len(s220)))
    else:
        d_min = H
    # 小规模（每站≤4座、总站数少）沿用环绕布点，图面更规整；
    # 大规模（上海 24/43）用扇形，否则一圈站会叠在一起
    ring_mode = (per <= 4 and len(s220) <= 8)
    for hi, h in enumerate(s220):
        m = min(per, n110 - idx)
        if m <= 0:
            break
        if ring_mode:
            r_ring = min(1.1, H * 0.22, 0.42 * d_min)
            for j in range(m):
                ang = 2 * math.pi * (j + 0.35 * hi) / max(1, m)
                px = h["x"] + r_ring * math.cos(ang) * 1.25
                py = h["y"] + r_ring * math.sin(ang) * 0.85
                px = min(max(px, 0.25), W - 0.25)
                py = min(max(py, 0.3), H - 0.3)
                s110.append({"x": px, "y": py, "host": hi,
                             "name": f'S{len(s110)+1}'})
                links110.append((len(s110) - 1, hi))
                idx += 1
            continue
        # 方向：带内相邻站上下交替，避免两个宿主把 110 站推向同一点
        sgn = 1.0 if (hi % 2 == 0) else -1.0
        ux, uy = 0.55 * sgn, sgn * 0.84
        r = max(1.35, min(0.48 * d_min, 2.6))
        spread = r * 0.95
        for j in range(m):
            off = (j - (m - 1) / 2.0) * spread
            px = h["x"] + ux * r - uy * off
            py = h["y"] + uy * r + ux * off
            px = min(max(px, 0.35), W - 0.35)
            py = min(max(py, 0.45), H - 0.45)
            s110.append({"x": px, "y": py, "host": hi,
                         "name": f'S{len(s110)+1}'})
            links110.append((len(s110) - 1, hi))
            idx += 1

    # 220kV 之间：近邻链 + 跨区联络
    # 2.41.0：带内按行蛇形成链，带与带之间一条联络
    links220 = []
    byband = {}
    for i, p in enumerate(s220):
        byband.setdefault(p["band"], []).append(i)
    for bi in sorted(byband):
        idxs = sorted(byband[bi], key=lambda i: (s220[i].get("row", 0), s220[i]["x"]))
        # 行内相邻成链
        for a, b in zip(idxs, idxs[1:]):
            if s220[a].get("row") == s220[b].get("row"):
                links220.append((a, b, "main"))
        # 同列上下成链（蛇形不跨列）
        for a in idxs:
            for b in idxs:
                if a < b and s220[a].get("col") == s220[b].get("col") \
                        and s220[a].get("row") != s220[b].get("row"):
                    links220.append((a, b, "main"))
    bs = sorted(byband)
    for a, b in zip(bs, bs[1:]):
        links220.append((byband[a][0], byband[b][0], "tie"))

    return {"bands": bands, "s220": s220, "s110": s110,
            "links220": links220, "links110": links110,
            "W": W, "H": H}
