# -*- coding: utf-8 -*-
"""n1 — N-1 转带校验。

2.9.0 新增。自检表能判"容载比超没超"，但答不了一个更要紧的问题：
坏一台主变、或者整座站失电，剩下的设备带不带得动。

两个口径分开算，别混：

- **主变 N-1**：站内一台主变故障，同站另一台带全部站负荷。
- **站 N-1**：整座站失电（母线故障、上级全停），负荷转给邻站。

判定给两条线：额定（100%）与短时允许过载（1.3 倍，按 GB/T 6451 油浸变短时过载能力取下限，
偏保守）。只看额定会误判——变压器事故过载半小时是常规手段。

结论分三档：可全带 / 短时过载可带 / 转带不足（给出缺额）。
"""
OVERLOAD = 1.3          # 短时允许过载倍数（保守取 1.3，不取 1.5）
PF = 0.95               # 功率因数，MW → MVA


def check(city, n110=None):
    """返回 {'220': {...}, '110': {...}}，每层含主变 N-1 与站 N-1。

    n110: 覆盖 110kV 站数，用于比较"7 座 vs 6 座"哪个 N-1 更稳。
    """
    out = {}
    for lvl, n, mva, n_per, load in (
        ("220", city.n220, city.t220["mva"], city.n_per_station,
         getattr(city, "load", 0)),
        ("110", n110 or city.n110, city.t110["mva"],
         getattr(city, "n_per110", city.n_per_station),
         getattr(city, "load110", getattr(city, "load", 0))),
    ):
        if not n or not mva:
            continue
        # 220kV 若有显式站型配比（mix），单站容量与台数按最大站型取，不能用默认 2 台
        if lvl == "220" and getattr(city, "cap_station_max", None):
            cap_station = city.cap_station_max
            n_per = int(round(city.units_max_station))
        else:
            cap_station = mva * n_per                  # 单站额定容量 MVA
        load_station = load / PF / n                   # 单站承担负荷 MVA
        s = {"n": n, "mva": mva, "n_per": n_per, "cap_station": cap_station,
             "load_station": load_station}

        # 主变 N-1：剩 n_per-1 台带本站负荷
        rest_tr = mva * (n_per - 1)
        s["tr"] = _judge(load_station, rest_tr)

        # 站 N-1：剩 n-1 座带全网负荷（220kV 用总容量减最大单站，mix 站型下才准）
        if lvl == "220" and getattr(city, "cap220", None):
            rest_st = city.cap220 - cap_station
        else:
            rest_st = cap_station * (n - 1)
        s["station"] = _judge(load / PF, rest_st)
        out[lvl] = s
    return out


def _judge(need, rest):
    """need 需要带的 MVA，rest 剩余额定容量。"""
    if rest <= 0:
        return {"ok": False, "rate": None, "verdict": "无备用", "gap": need}
    rate = need / rest
    if rate <= 1.0:
        v = "可全带"
        ok = True
    elif rate <= OVERLOAD:
        v = f"短时过载可带（{rate*100:.0f}%）"
        ok = True
    else:
        v = f"转带不足（{rate*100:.0f}%）"
        ok = False
    return {"ok": ok, "rate": rate, "verdict": v,
            "gap": max(0.0, need - rest * OVERLOAD)}


def table(city, n110=None):
    """报审用表格行：[(电压层, 校核工况, 单站容量, 故障后需带, 剩余容量, 负载率, 结论)]。"""
    res = check(city, n110=n110)
    out = []
    for lvl in ("220", "110"):
        if lvl not in res:
            continue
        s = res[lvl]
        for key, name, need, rest in (
            ("tr", f"主变 N-1（{s['n_per']} 台中失 1 台）",
             s["load_station"], s["mva"] * (s["n_per"] - 1)),
            ("station", f"站 N-1（{s['n']} 座中失 1 座）",
             s["load_station"] * s["n"], s["cap_station"] * (s["n"] - 1)),
        ):
            j = s[key]
            out.append((f"{lvl}kV", name, f"{s['cap_station']:.0f} MVA",
                        f"{need:.1f} MVA", f"{rest:.0f} MVA",
                        f"{j['rate']*100:.0f}%" if j["rate"] is not None else "—",
                        j["verdict"]))
    ch = channel_row(city, n110=n110)
    if ch:
        out.append(ch)
    return out


def summary(city):
    """一句话结论，给自检表与命令行用。"""
    res = check(city)
    bad = []
    tight = []
    for lvl, s in res.items():
        for key, label in (("tr", "主变 N-1"), ("station", "站 N-1")):
            if not s[key]["ok"]:
                bad.append(f"{lvl}kV {label}（缺 {s[key]['gap']:.0f} MVA）")
            elif s[key]["rate"] and s[key]["rate"] > 0.85:
                tight.append((s[key]["rate"], f"{lvl}kV {label}"))
    ch = channel(city)
    if ch:
        if not ch["ok"]:
            bad.append(f"110kV 转带通道（缺 {ch['gap']:.0f} MVA）")
        elif ch["rate"] and ch["rate"] > 0.85:
            tight.append((ch["rate"], "110kV 转带通道"))
    if bad:
        return "转带不足：" + "；".join(bad) + "。"
    s = "主变、站、通道三层 N-1 均可转带。"
    if tight:
        r, label = max(tight)
        s += f"最紧的是{label}（{r*100:.0f}%），负荷再增会先卡在这里。"
    return s


# ---------------------------------------------------------------- 通道层（2.10.0）

def channel(city, n110=None):
    """110kV 站 N-1 的转带通道：光有容量不够，10kV 环网得送得过去。

    失一座 110kV 站，负荷要靠邻站的 10kV 环网馈线反向转带。
    每站可用的环网回数 = 环网总回数 / 站数；
    每回可再送 = 单回额定 × 1.3 − 该回当前负荷（允许短时过载，与容量层同口径）。
    """
    n = n110 or getattr(city, "n110", 0)
    f_n = getattr(city, "feeder_n", 0) or 0
    ring = getattr(city, "ring_feeder_n", 0) or 0
    per_mw = getattr(city, "feeder_mw", 0) or 0
    rate = getattr(city, "feeder_rate", 0) or 0
    if not (n and ring and per_mw and rate):
        return None

    p_rated = per_mw / rate                       # 单回额定 MVA
    per_station = ring / n                        # 每站可用环网回数
    spare_per = p_rated * OVERLOAD - per_mw       # 每回还能送多少
    avail = per_station * spare_per
    need = (getattr(city, "load110", getattr(city, "load", 0)) / PF) / n
    return {
        "n": n, "ring": ring, "per_station": per_station,
        "p_rated": p_rated, "spare_per": spare_per,
        "need": need, "avail": avail,
        "ok": avail >= need,
        "rate": need / avail if avail > 0 else None,
        "gap": max(0.0, need - avail),
    }


def channel_row(city, n110=None):
    ch = channel(city, n110=n110)
    if not ch:
        return None
    return ("110kV",
            f"站 N-1 转带通道（10kV 环网 {ch['per_station']:.0f} 回/站）",
            "—", f"{ch['need']:.1f} MVA", f"{ch['avail']:.1f} MVA",
            f"{ch['rate']*100:.0f}%",
            "可转带" if ch["ok"] else f"通道不足（缺 {ch['gap']:.0f} MVA）")
