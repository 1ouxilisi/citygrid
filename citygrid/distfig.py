# -*- coding: utf-8 -*-
"""distfig — 由 City 直接出 10kV 配电网网格划分图（A1）。

2.0.0 新增。把 C-11 那张手绘图变成参数化输出：给定负荷与面积，
自动定网格数、行列、A/B/C 分区、每格负荷与出线，画站、开闭所节点与母线。

分区规则（可复现《10kV 配电网网格化规划》的 5/6/4 分布）：
取网格中心到图面中心的"加权距离" 0.12·Δc²+Δr²（Δc、Δr 按半宽归一），
横向压权使同一行的格优先同属一类，前 1/3 为 A、次 40% 为 B、其余为 C。
5×3 布局下 A 恰好成中间一整排（5 格），B 6 格、C 4 格。
"""

import math

from .drawlib import Sheet

TYPE_C = {"A": 1, "B": 8, "C": 5}
TYPE_F = {"A": 254, "B": 255, "C": 253}
W_TYPE = {"A": 1.40, "B": 0.85, "C": 0.72}      # 类型负荷权重（标定自本项目实测）


MAX_CELL = 30          # 单页 A1 最多画 30 格，再密就看不清了


def _layout(n_grid):
    """格数 → (列, 行)。按 1.6:1 的横竖比取整；返回的行列会补满，不留缺角。"""
    cols = max(2, int(round(math.sqrt(n_grid * 1.6))))
    rows = max(1, int(math.ceil(n_grid / cols)))
    return cols, rows


def _score(c, r, cols, rows):
    """到中心的有权距离：横向压权，使 A 类成"中心整排"而非十字。"""
    dc = (c - (cols - 1) / 2) / max(1.0, cols / 2)
    dr = (r - (rows - 1) / 2) / max(1.0, rows / 2)
    return 0.12 * dc * dc + dr * dr


def plan_grid(city):
    """返回网格列表 [(id, 类型, 负荷, 出线, 开闭所, 列, 行)] 与布局。"""
    area = city.c["area_km2"]
    # 每格约 4km²，但整张图最多 30 格；面积大到县域量级时按格数反推每格面积（格变大，不是画密）
    n_req = max(4, min(MAX_CELL, int(round(area / 4.0))))
    cols, rows = _layout(n_req)
    cells = [(c, r) for r in range(rows) for c in range(cols)]   # 补满，避免最后一行缺角
    # 按有权距离排序，前 1/3 为 A、其次 40% 为 B、其余 C（5×3 时恰为 5/6/4）
    ranked = sorted(cells, key=lambda k: _score(k[0], k[1], cols, rows))
    n_a = max(1, int(round(len(cells) / 3.0)))
    n_b = max(1, int(round(len(cells) * 0.4)))
    types = {}
    for i, cell in enumerate(ranked):
        types[cell] = "A" if i < n_a else ("B" if i < n_a + n_b else "C")

    tot_w = sum(W_TYPE[t] for t in types.values())
    mws = {cell: city.load * W_TYPE[t] / tot_w for cell, t in types.items()}

    # 出线按每回 3.80MW 取整，再按总数校正到 city.feeder_n
    raw = {cell: max(2, int(round(mws[cell] / 3.80))) for cell in cells}
    diff = city.feeder_n - sum(raw.values())
    order = sorted(cells, key=lambda k: -mws[k])
    i = 0
    while diff != 0 and order:
        k = order[i % len(order)]
        if diff > 0:
            raw[k] += 1
            diff -= 1
        elif raw[k] > 2:
            raw[k] -= 1
            diff += 1
        i += 1
        if i > 500:
            break

    # 开闭所：先按每所 3.5 回取整，再用最大余数法补足到 city.open_n（总数须与文档一致）
    quota = {cell: raw[cell] / 3.5 for cell in cells}
    nopen = {cell: max(1, int(quota[cell])) for cell in cells}
    deficit = city.open_n - sum(nopen.values())
    if deficit > 0:
        for cell in sorted(cells, key=lambda k: -(quota[k] - int(quota[k])))[:deficit]:
            nopen[cell] += 1
    elif deficit < 0:
        for cell in sorted(cells, key=lambda k: quota[k] - int(quota[k]))[:(-deficit)]:
            if nopen[cell] > 1:
                nopen[cell] -= 1

    # 馈线组：每格按 出线/2.625 取整，再用最大余数法补足到 city.group_n（84 回 → 32 组）
    gn_total = getattr(city, "group_n", None) or max(1, round(city.feeder_n / 2.625))
    gq = {cell: raw[cell] / 2.625 for cell in cells}
    ngrp = {cell: max(1, int(gq[cell])) for cell in cells}
    gdef = gn_total - sum(ngrp.values())
    if gdef > 0:
        for cell in sorted(cells, key=lambda k: -(gq[k] - int(gq[k])))[:gdef]:
            ngrp[cell] += 1
    elif gdef < 0:
        for cell in sorted(cells, key=lambda k: gq[k] - int(gq[k]))[:(-gdef)]:
            if ngrp[cell] > 1:
                ngrp[cell] -= 1

    # 编号：A → B → C 分块，同类内按行从上到下、列从左到右
    # （与《10kV 配电网网格化规划》表 2 的 G01~G05 / G06~G11 / G12~G15 一致）
    order_t = {"A": 0, "B": 1, "C": 2}
    cells_sorted = sorted(cells, key=lambda k: (order_t[types[k]], -k[1], k[0]))
    grid = []
    for i, cell in enumerate(cells_sorted, 1):
        c, r = cell
        grid.append((f"G{i:02d}", types[cell], mws[cell], raw[cell], nopen[cell],
                     ngrp[cell], c, r))
    return grid, cols, rows


def draw(city, path, scale_text="1:25000", stage="规划阶段"):
    """画 A1 网格划分图并导出 PDF。"""
    grid, cols, rows = plan_grid(city)
    area = city.c["area_km2"]
    km = 2.0                                     # 每格 2km × 2km
    gs = 100                                     # 图面 100mm/格

    S = Sheet(841, 594, scale=1.0, name="10kV配电网网格划分图", no="C-11")
    S.add_frame(project=f'{city.name} 城市电网规划',
                subtitle="10kV 配电网网格划分与馈线组规划图",
                designed="citygrid", drawn="citygrid", checked="—",
                date="自动生成", drawing_no="C-11", scale_text=scale_text,
                stage=stage, rev_no="A", rev_date="—", rev_desc="自动出图")

    M = "NET"

    def T(x, y, s, h=2.4, al="center", va="center", c=7):
        S.text(x, y, s, h=max(2.0, h), align=al, valign=va, color=c, layer=M + "-T")

    def L_(x1, y1, x2, y2, lw=0.5, c=7, dash=None):
        S.line(x1, y1, x2, y2, lw=lw, color=c, dash=dash, layer=M)

    T(52, 566, "10kV 配电网网格划分与馈线组规划图", 5.0, al="left", c=1)
    T(52, 552, f"{area:.0f}km² 分 {len(grid)} 格 · 出线 {city.feeder_n} 回 · "
               f"开闭所 {city.open_n} 座 · 环网柜 {city.ring_n} 座 · 最大负荷 {city.load:.0f}MW",
      2.2, al="left", c=8)

    # 范围框：网格居中，四周留 1 格宽
    W, H = (cols + 2) * gs, (rows + 2) * gs
    maxw, maxh = 600, 400
    k = min(maxw / W, maxh / H, 1.0)
    W, H = W * k, H * k
    gs_ = gs * k
    X0, Y0 = 50, 120 + (400 - H) / 2
    T(X0, Y0 + H + 10, f"规划范围 {km * cols + 2 * km:.0f}km × {km * rows + 2 * km:.0f}km；"
                       f"建设用地 {area:.0f}km²，分 {len(grid)} 格（每格 {km:.0f}km×{km:.0f}km）",
      2.4, al="left", c=8)
    S.rect(X0, Y0, W, H, lw=1.2, color=8, layer=M)

    GX0, GY0 = X0 + gs_, Y0 + gs_

    for gid, typ, mw, nf, nopen, ngrp, c, r in grid:
        x, y = GX0 + c * gs_, GY0 + r * gs_
        S.rect(x, y, gs_, gs_, lw=0.9, color=TYPE_C[typ], fill=TYPE_F[typ], layer=M)
        T(x + 6 * k, y + gs_ - 12 * k, gid, 3.4, al="left", c=7)
        T(x + gs_ - 6 * k, y + gs_ - 12 * k, f"{typ} 类", 2.6, al="right", c=TYPE_C[typ])
        T(x + gs_ / 2, y + 64 * k, f"{mw:.0f} MW", 4.0, c=7)
        T(x + gs_ / 2, y + 52 * k, f"{nf} 回出线", 2.8, c=8)
        T(x + gs_ / 2, y + 42 * k, f"开闭所 {nopen}　馈线组 {ngrp}", 2.4, c=8)
        y1 = y + 26 * k
        L_(x + 4 * k, y1, x + gs_ - 4 * k, y1, lw=1.2, c=TYPE_C[typ])
        if nf >= 5:
            L_(x + 4 * k, y + 17 * k, x + gs_ - 4 * k, y + 17 * k, lw=1.2, c=TYPE_C[typ])
        if nopen <= 8:
            for j in range(nopen):
                cx = x + gs_ * (j + 1) / (nopen + 1)
                S.rect(cx - 3.2 * k, y1 - 3.2 * k, 6.4 * k, 6.4 * k,
                       lw=0.5, color=7, fill=15, layer=M)
        else:
            # 单格开闭所超过 8 座，方框会糊成一条黑带，改画母线并标总数
            T(x + gs_ / 2, y1 + 3.5 * k, f"开闭所 {nopen} 座（示意）", 2.2, c=8)

    # 站：220kV 两座放在中间行两端，110kV 均布
    def station(x, y, kv, name, big=False, side=False, left=False):
        s = (9.0 if big else 7.0) * k
        S.rect(x - s, y - s, 2 * s, 2 * s, lw=1.0, color=7, fill=15, layer=M)
        if big:
            S.rect(x - s + 2.6 * k, y - s + 2.6 * k, 2 * s - 5.2 * k, 2 * s - 5.2 * k,
                   lw=0.6, color=7, layer=M)
        if left:   # 格交界上的站：名字在左，电压紧跟其下
            T(x - s - 5 * k, y + 3 * k, name, 2.8, al="right", c=7)
            T(x - s - 5 * k, y - 5 * k, kv, 2.3, al="right", c=8)
        elif side:   # 留白带上的站：名字在右，电压紧跟其下
            T(x + s + 5 * k, y + 3 * k, name, 2.8, al="left", c=7)
            T(x + s + 5 * k, y - 5 * k, kv, 2.3, al="left", c=8)
        else:      # 格线上的站：名字在上、电压在下
            T(x, y + s + 9 * k, name, 2.8, c=7)
            T(x, y - s - 8 * k, kv, 2.4, c=8)

    mid_r = (rows - 1) / 2
    a_x, b_x = GX0 + gs_, GX0 + (cols - 1) * gs_
    a_y = b_y = GY0 + mid_r * gs_
    station(a_x, a_y, "220kV", "A 站", big=True, left=True)
    station(b_x, b_y, "220kV", "B 站", big=True, left=True)
    L_(a_x, a_y, b_x, b_y, lw=0.6, c=3, dash="center")
    T((a_x + b_x) / 2, a_y + 16 * k, "110kV 链式联络（A—B 双回）", 2.4, c=3)

    # 110kV 站放在网格上下两侧的留白带内，不与格内文字重叠
    n110 = min(6, max(2, getattr(city, "n110", 6)))
    for i in range(n110):
        top = (i % 2 == 0)
        sl = i // 2                     # 注意：不能再用 k，k 是全局图幅缩放系数
        span = max(1, (n110 + 1) // 2 - 1)
        fx = GX0 + gs_ * (0.75 + (sl * (cols - 1.5) / span if span else 0))
        fy = (GY0 - gs_ / 2) if top else (GY0 + rows * gs_ + gs_ / 2)
        station(fx, fy, "110kV", f"S{i + 1}", side=True)

    # 右侧统计
    TX, TY = 668, 512
    T(TX, TY, "网格负荷与出线分配", 3.0, al="left", c=7)
    S.line(TX, TY - 6, TX + 138, TY - 6, lw=0.6, color=7, layer=M)
    for cx, cn in [(TX + 2, "网格"), (TX + 26, "类"), (TX + 44, "负荷"),
                   (TX + 70, "出线"), (TX + 94, "开闭所"), (TX + 118, "馈线组")]:
        T(cx, TY - 14, cn, 2.4, al="left", c=7)
    S.line(TX, TY - 19, TX + 138, TY - 19, lw=0.35, color=9, layer=M)
    yy = TY - 29
    step = min(11.2, 170 / max(1, len(grid)))
    for gid, typ, mw, nf, nopen, ngrp, _c, _r in grid:
        T(TX + 2, yy, gid, 2.3, al="left", c=7)
        T(TX + 26, yy, typ, 2.3, al="left", c=TYPE_C[typ])
        T(TX + 44, yy, f"{mw:.0f}", 2.3, al="left", c=7)
        T(TX + 70, yy, f"{nf}", 2.3, al="left", c=7)
        T(TX + 94, yy, f"{nopen}", 2.3, al="left", c=7)
        T(TX + 118, yy, f"{ngrp}", 2.3, al="left", c=7)
        yy -= step
    S.line(TX, yy + 4, TX + 138, yy + 4, lw=0.35, color=9, layer=M)
    T(TX + 2, yy - 5, "合计", 2.5, al="left", c=7)
    T(TX + 44, yy - 5, f"{city.load:.0f}", 2.5, al="left", c=7)
    T(TX + 70, yy - 5, f"{city.feeder_n}", 2.5, al="left", c=7)
    T(TX + 94, yy - 5, f"{city.open_n}", 2.5, al="left", c=7)
    T(TX + 118, yy - 5, f"{sum(r[5] for r in grid)}", 2.5, al="left", c=7)

    # 图例
    LX, LY = 668, 288
    T(LX, LY, "图  例", 3.0, al="left", c=7)
    S.line(LX, LY - 6, LX + 138, LY - 6, lw=0.6, color=7, layer=M)
    items = [("rect", 254, 1, "A 类网格（中心区）"),
             ("rect", 255, 8, "B 类网格（一般市区）"),
             ("rect", 253, 5, "C 类网格（产业区）"),
             ("sq2", None, 7, "220kV 变电站"),
             ("sq1", None, 7, "110kV 变电站"),
             ("op", None, 7, "开闭所"),
             ("line", None, 1, "10kV 母线"),
             ("dash", None, 3, "110kV 链式联络"),
             ("dot", None, 3, "馈线组联络（环网）")]
    yy = LY - 16
    for kind, fill, col, txt in items:
        if kind == "rect":
            S.rect(LX, yy - 4.5, 16, 9, lw=0.6, color=col, fill=fill, layer=M)
        elif kind == "sq2":
            S.rect(LX + 2, yy - 6, 12, 12, lw=0.9, color=7, fill=15, layer=M)
            S.rect(LX + 4.4, yy - 3.6, 7.2, 7.2, lw=0.5, color=7, layer=M)
        elif kind == "sq1":
            S.rect(LX + 4, yy - 5, 10, 10, lw=0.8, color=7, fill=15, layer=M)
        elif kind == "op":
            S.rect(LX + 6, yy - 3.2, 6.4, 6.4, lw=0.5, color=7, fill=15, layer=M)
        elif kind == "line":
            L_(LX, yy, LX + 16, yy, lw=1.2, c=1)
        elif kind == "dash":
            L_(LX, yy, LX + 16, yy, lw=0.6, c=3, dash="center")
        elif kind == "dot":
            L_(LX, yy, LX + 16, yy, lw=0.6, c=3, dash="dot")
        T(LX + 22, yy, txt, 2.4, al="left", c=7)
        yy -= 13

    # 说明
    T(52, 104, "说  明", 2.8, al="left", c=7)
    notes = [
        f"1. 网格按每格 {city.c['area_km2']/max(len(grid),1):.1f}km² 划分，共 {len(grid)} 格；A/B/C 三类按加权距离(0.12·Δc²+Δr²)排序后分段，A 类优先成整排。",
        "2. 每格 2 段 10kV 母线，正常各带 55% 负荷；N-1 时组内其余回线转带，单回带 110%，电缆短时允许 1.2 倍过载 2 小时。",
        f"3. 出线 {city.feeder_n} 回按每回 3.80MW 分配并校核到总数，组成 {sum(r[5] for r in grid)} 个馈线组（每组 2~3 回）；"
        f"开闭所 {city.open_n} 座、环网柜 {city.ring_n} 座。",
        f"4. 环网率 85%：环网 {getattr(city, 'ring_feeder_n', round(city.feeder_n*0.85))} 回 + 放射 {getattr(city, 'radial_feeder_n', city.feeder_n - round(city.feeder_n*0.85))} 回（产业区单辐射）。",
        "5. 本图由 citygrid 自动生成：改负荷或面积重跑即得新图，不需要重画。",
    ]
    yy = 94
    for ln in notes:
        T(52, yy, ln, 2.3, al="left", c=7)
        yy -= 10

    S.to_pdf(path)
    return path
