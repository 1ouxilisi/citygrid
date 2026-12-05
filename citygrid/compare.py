# -*- coding: utf-8 -*-
"""compare — 两套参数（或两套站数）的方案对比。

2.2.0 新增。规划评审最常被问的一句是"为什么不建第 3 座 220kV 站"，
回答需要的不是定性说法，而是同一负荷下两套方案的指标差：
容载比降多少、投资加多少、短路电流变不变、可靠性动没动。

用法：
    citygrid compare -a base.json -b plus1.json

对比口径统一在 City.compute() 之后取，不做二次加工；投资差只叠站本体与
进出线（线路与配网不随站数变），所以 A 方案的单位投资仍等于原值。
"""

# 判定阈值：(下限, 上限, 说明)。容载比是区间量——低于下限是容量不足，
# 高于上限是容量过剩（投资浪费），两者都不合规，但方向相反，不能只判一头。
LIMITS = {
    "r220": (1.8, 2.0, "容载比合理区间"),
    "r110": (1.8, 2.1, "容载比合理区间"),
    "ik10p": (None, 20.0, "KYN28A-12 开关柜额定开断"),
    "ik220": (None, 40.0, "220kV 设备额定开断"),
    "ik110": (None, 31.5, "110kV 设备额定开断"),
}


def _judge(key, v):
    if key not in LIMITS:
        return ""
    lo, hi, _ = LIMITS[key]
    if hi is not None and v > hi:
        return f"过高（限 {hi}，容量过剩）" if lo is not None else f"超限（限 {hi}）"
    if lo is not None and v < lo:
        return f"过低（限 {lo}，容量不足）"
    return "合格"


def diff(ca, cb, line_cost=5000):
    """返回对比行列表。ca/cb 为已 compute 的 City。

    line_cost：每座 220kV 站的进出线走廊造价（万元），默认 5000，
    与《站址与线路走廊规划》的"单站 2.2 亿（本体 1.7 + 进出线 0.5）"一致。
    """
    # 投资：City.inv 是全口径（本体+线路+配网），站数变化只叠本体与进出线，
    # 以 A 为基准，B 按站数差增量，避免把基准方案的进出线重复计一次。
    per_station = ca.st_cost + line_cost
    inv_a = ca.inv
    # 算例若已按「站本体实算 + 进出线按站 + 线网按指标」拆过（unit_cost_line_yuan_kw），
    # 站数差已体现在 inv 里，不再叠加，否则重复计一次本体。
    _split = cb.c.get("unit_cost_line_yuan_kw") is not None
    inv_b = cb.inv if _split else cb.inv + (cb.n220 - ca.n220) * per_station

    rows = []

    def add(name, unit, a, b, key=None, fmt="{:.2f}"):
        rows.append({
            "name": name, "unit": unit,
            "a": fmt.format(a) if a is not None else "—",
            "b": fmt.format(b) if b is not None else "—",
            "delta": (b - a) if (a is not None and b is not None) else None,
            "judge": _judge(key, b) if key else "",
        })

    add("220kV 站数", "座", ca.n220, cb.n220, fmt="{:.0f}")
    add("220kV 变电容量", "MVA", ca.cap220, cb.cap220)
    add("220kV 容载比", "—", ca.r220, cb.r220, key="r220")
    add("110kV 站数", "座", ca.n110, cb.n110, fmt="{:.0f}")
    add("110kV 容载比", "—", ca.r110, cb.r110, key="r110")
    add("220kV 母线短路", "kA", ca.ik220, cb.ik220, key="ik220", fmt="{:.1f}")
    add("110kV 母线短路", "kA", ca.ik110, cb.ik110, key="ik110", fmt="{:.1f}")
    add("10kV 并列短路", "kA", ca.ik10p, cb.ik10p, key="ik10p", fmt="{:.1f}")
    add("10kV 出线", "回", ca.n10, cb.n10, fmt="{:.0f}")
    add("开闭所", "座", ca.open_n, cb.open_n, fmt="{:.0f}")
    add("配电自动化终端", "套", ca.term_total, cb.term_total, fmt="{:.0f}")
    add("静态投资", "万元", inv_a, inv_b, fmt="{:,.0f}")
    add("单位投资", "元/kW",
        inv_a * 1e4 / (ca.load * 1000), inv_b * 1e4 / (cb.load * 1000),
        fmt="{:,.0f}")
    return rows


def summary(rows):
    """从对比行里提炼结论句（评审要的两三句）。"""
    def get(n):
        for r in rows:
            if r["name"] == n:
                return r
        return None

    out = []
    r220 = get("220kV 容载比")
    if r220 and r220["delta"] is not None:
        a_ok = "合格" in r220["judge"] or r220["judge"] == ""
        out.append(f'220kV 容载比 {r220["a"]} → {r220["b"]}'
                   f'（{"进" if r220["delta"] > 0 else "退"} {abs(r220["delta"]):.2f}）')
    inv = get("静态投资")
    if inv and inv["delta"] is not None:
        out.append(f'投资 {inv["a"]} → {inv["b"]} 万元，'
                   f'增加 {inv["delta"]:,.0f} 万元（{inv["delta"]/1e4:.2f} 亿元）')
    unit = get("单位投资")
    if unit and unit["delta"] is not None:
        out.append(f'单位投资 {unit["a"]} → {unit["b"]} 元/kW，'
                   f'增加 {unit["delta"]:,.0f} 元/kW')
    return out
