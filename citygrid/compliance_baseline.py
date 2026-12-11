# -*- coding: utf-8 -*-
"""合规基线：用公开数据能判定的那几条，先把中国城市跑一遍（2.52.0）

为什么要有这个模块

二十条规则里，有十三条必须拿到客户的内部数据才能判（短路参数、线路长度、
单回负载率、造价……）。没有内部数据就判，只能编。所以这版只做一件事：
把**光靠公开数据就能判定的那几条**，在真实样本上跑一遍，给出一条可对外引用
的行业基线。

这样做有两个直接后果，都是刻意的：

一、判定范围写死在代码里（JUDGEABLE），不假装二十条全跑。客户拿到报告第一
    眼看到「6 项可判 / 14 项需内部数据」，比看到二十项全绿更可信——因为二十
    项全绿说明根本没看他的数据。

二、单站容量一律标注为「按平均站型近似」。真实单站容量公开数据里不给，用
    总容量除以座数得到的是平均值；平均值会让 R13/R18/R19 偏乐观（真实最大
    站通常大于平均站）。报告里必须写明这个偏差方向，不能只写「约」。

分母口径

负荷密度和容载比的口径差异能差五倍，所以判定时按 scope 取不同限值：
全域型（县域/地级市）行政面积含大量乡村，密度被稀释，只在 county 档内比；
城市型（市辖区/新区）才与 urban 档可比。
"""
from __future__ import annotations

import json
import os
from statistics import median

_HERE = os.path.dirname(os.path.abspath(__file__))
_PATHS = [os.path.join(_HERE, "..", "..", "..", "真实样本", "samples.json"),
          os.path.join(_HERE, "examples", "samples.json")]

# GB/T 50293—2014 表 6.2.5（220~330kV，7%~12% 档；35~110kV，7%~12% 档）
R220_MIN2, R220_MAX2 = 1.7, 2.0
R220_MIN3, R220_MAX3 = 1.8, 2.1
R110_MIN, R110_MAX = 1.9, 2.1

# GB 50613—2010 6.2.3 供电分区 + 项目经验区间（密度不是规范限值，须专项论证）
DEN_BAND = {"县域": (0.1, 1.5), "城市": (3.0, 15.0)}

# 这六条是「公开数据判定」的全部范围。写死在这里，是为了让报告能自己说明
# 边界，而不是靠一段文字解释。
JUDGEABLE = ["R01a", "R02", "R03", "R10", "R11", "R13", "R18", "R19"]

# 能判的之外，其余规则的缺失原因，按数据依赖归类（报告里逐组列出）
NOT_JUDGEABLE = [
    ("R04", "220kV 母线短路电流", "需系统短路容量与主变阻抗"),
    ("R05", "110kV 母线短路电流", "需上级系统等值阻抗"),
    ("R06", "10kV 母线短路电流（分列）", "需主变 uk%、接线方式"),
    ("R07", "10kV 母线短路电流（并列）", "需母联运行方式"),
    ("R08", "10kV 供电半径", "需出线路径与地理数据"),
    ("R09", "单位投资", "需概算书"),
    ("R12", "220kV 单站造价", "需概算书"),
    ("R14", "配电室单台配变容量", "需设备台账"),
    ("R15", "箱式变电站单台容量", "需设备台账"),
    ("R16", "10kV 单回线路负载率", "需出线负荷实测"),
    ("R17", "每座开闭所带出线回数", "需配网结构台账"),
]


def load(path=None):
    for p in ([path] if path else _PATHS):
        if p and os.path.exists(p):
            d = json.load(open(p, encoding="utf-8"))
            return d.get("samples", d) if isinstance(d, dict) else d
    return []


def _band(peak):
    if peak is None:
        return None
    if peak < 500:
        return "小型（<500MW）"
    if peak < 1500:
        return "中型（500~1500MW）"
    if peak < 3000:
        return "大型（1500~3000MW）"
    return "特大型（>3000MW）"


def _scope_key(scope):
    """把样本的口径归到密度限值档：县域走 county，市辖区/新区/市区走 urban"""
    s = scope or ""
    return "县域" if ("县" in s or "全域" == s or "全市" in s) else "城市"


def audit(sample):
    """单城市判定。只返回能判的项，判不了的留空由上层统一说明。"""
    p = sample.get("peak_mw")
    a = sample.get("area_km2")
    n220, c220 = sample.get("n220"), sample.get("cap220_mva")
    n110, c110 = sample.get("n110"), sample.get("cap110_mva")
    sk = _scope_key(sample.get("scope"))
    out = {"name": sample.get("name"), "scope": sample.get("scope", ""),
           "province": sample.get("province", ""), "peak_mw": p,
           "band": _band(p), "rows": [], "source": sample.get("source", "")}

    def add(rid, item, val, lo, hi, ok, note=""):
        out["rows"].append({"id": rid, "item": item, "value": val,
                            "lo": lo, "hi": hi, "ok": ok, "note": note})

    # R01a 220kV 容载比（2 台主变/站口径）
    if p and c220:
        r = c220 / p
        add("R01a", "220kV 容载比", r, R220_MIN2, R220_MAX2,
            R220_MIN2 <= r <= R220_MAX2, "主变台数未知，按 2 台/站口径")
    # R02 110kV 容载比
    if p and c110:
        r = c110 / p
        add("R02", "110kV 容载比", r, R110_MIN, R110_MAX,
            R110_MIN <= r <= R110_MAX)
    # R03 负荷密度（按口径取限值）
    if p and a:
        d = p / a
        lo, hi = DEN_BAND[sk]
        add("R03", "负荷密度", d, lo, hi, lo <= d <= hi,
            ("%s口径" % sk))
    # R10 / R11 站数强制性条文
    if n220 is not None:
        add("R10", "220kV 站数", n220, 2, None, n220 >= 2,
            "GB 50059 第 3.1.3 条，强制性")
    if n110 is not None:
        add("R11", "110kV 站数", n110, 2, None, n110 >= 2,
            "GB 50059 第 3.1.3 条，强制性")
    # R13 单站容量占总负荷比（平均站型近似）
    if p and c220 and n220:
        share = (c220 / n220) / p
        add("R13", "单站容量/总负荷", share, None, 1.2, share <= 1.2,
            "平均站型近似，真实最大站更大，故实测值只会更高")
    # R18 / R19 站级 N-1 备用率（平均站型近似）
    if p and c220 and n220:
        n1s = (c220 - c220 / n220) / p
        add("R18", "220kV 站级 N-1 备用率", n1s, 1.0, None, n1s >= 1.0,
            "平均站型近似")
    if p and c110 and n110:
        n1s = (c110 - c110 / n110) / p
        add("R19", "110kV 站级 N-1 备用率", n1s, 1.0, None, n1s >= 1.0,
            "平均站型近似")
    out["nbad"] = sum(1 for r in out["rows"] if not r["ok"])
    out["nall"] = len(out["rows"])
    return out


def table(rows=None, scope="all"):
    audits = [audit(s) for s in (rows if rows is not None else load())]
    if scope == "urban":
        audits = [x for x in audits if _scope_key(x["scope"]) == "城市"]
    elif scope == "county":
        audits = [x for x in audits if _scope_key(x["scope"]) == "县域"]
    return audits


def hit_rank(audits):
    """挂点排行：哪条规则最容易不通过。分母是「该条被判定过的样本数」，
    不是样本总数——否则算不了的样本会把通过率稀释成假的。"""
    cnt, tot = {}, {}
    item = {}
    for a in audits:
        for r in a["rows"]:
            tot[r["id"]] = tot.get(r["id"], 0) + 1
            item[r["id"]] = r["item"]
            if not r["ok"]:
                cnt[r["id"]] = cnt.get(r["id"], 0) + 1
    out = [{"id": k, "item": item[k], "bad": cnt.get(k, 0), "n": tot[k],
            "rate": (cnt.get(k, 0) / tot[k]) if tot[k] else 0.0} for k in tot]
    out.sort(key=lambda x: (-x["rate"], -x["bad"]))
    return out


def medians(audits):
    """按规模分档给中位数。分档是为了让「你偏高还是偏低」有个可比参照，
    全样本中位数在县域和大城市混在一起时没有意义。"""
    groups = {}
    for a in audits:
        if not a["band"]:
            continue
        g = groups.setdefault(a["band"], {"n": 0, "r220": [], "r110": [], "den": []})
        g["n"] += 1
        for r in a["rows"]:
            if r["id"] == "R01a":
                g["r220"].append(r["value"])
            elif r["id"] == "R02":
                g["r110"].append(r["value"])
            elif r["id"] == "R03":
                g["den"].append(r["value"])
    order = ["小型（<500MW）", "中型（500~1500MW）", "大型（1500~3000MW）", "特大型（>3000MW）"]
    out = []
    for k in order:
        if k in groups:
            g = groups[k]
            out.append({"band": k, "n": g["n"],
                        "r220": median(g["r220"]) if g["r220"] else None,
                        "r110": median(g["r110"]) if g["r110"] else None,
                        "den": median(g["den"]) if g["den"] else None})
    return out


def coverage(rows=None):
    """公开数据覆盖率。这是整份基线最有价值的一张表——它量化了「公开数据
    能支撑到哪一步」，而不是含糊地说一句「数据有限」。

    字段缺失不是采集不力，是这类数据本来就不进公开发布口径：地方政府公示
    讲的是「有几座站、最高负荷多少」，主变容量和台数属于运行资料。
    """
    rows = rows if rows is not None else load()
    fields = [("peak_mw", "最高负荷"), ("area_km2", "供电面积"),
              ("n220", "220kV 站数"), ("cap220_mva", "220kV 主变容量"),
              ("n110", "110kV 站数"), ("cap110_mva", "110kV 主变容量"),
              ("n35", "35kV 站数"), ("cap35_mva", "35kV 主变容量")]
    out = []
    for k, label in fields:
        have = sum(1 for r in rows if r.get(k) not in (None, "", 0))
        out.append({"key": k, "label": label, "have": have, "n": len(rows),
                    "rate": have / len(rows) if rows else 0.0})
    out.sort(key=lambda x: x["rate"])
    return out


def _fmt(v, nd=2):
    if v is None:
        return "—"
    if isinstance(v, int):
        return str(v)
    return ("%%.%df" % nd) % v


def report(rows=None, project="", lang="zh", version=None):
    rows = rows if rows is not None else load()
    audits = table(rows)
    if not audits:
        return "无样本。\n"
    cov = coverage(rows)
    rank = hit_rank(audits)
    med = medians(audits)
    n_all = len(audits)
    total_rows = sum(a["nall"] for a in audits)
    total_bad = sum(a["nbad"] for a in audits)
    nbad_city = sum(1 for a in audits if a["nbad"] > 0)
    L = []
    A = L.append

    r220_n = sum(1 for a in audits for r in a["rows"] if r["id"] == "R01a")

    if lang == "en":
        A("# Compliance baseline — %d real cities, public data only" % n_all)
        A("")
        c220_n = sum(1 for r in rows if r.get("cap220_mva"))
        A("**Headline: of %d cities, %d publish 220 kV transformer capacity, and only "
          "%d of those also publish peak load — enough to form a single ratio.** Not "
          "because the arithmetic is hard, but because capacity and unit counts are "
          "operating data, not press-release data. The most useful finding here is "
          "where the public record stops." % (n_all, c220_n, r220_n))
        A("")
        A("## Public data coverage — the important table")
        A("")
        A("| Field | Cities with value | Coverage |")
        A("|---|---|---|")
        for c in cov:
            A("| %s | %d / %d | %.0f%% |" % (c["label"], c["have"], c["n"], c["rate"] * 100))
        A("")
    else:
        A("# 合规基线 —— %d 个真实城市，只用公开数据" % n_all)
        A("")
        c220_n = sum(1 for r in rows if r.get("cap220_mva"))
        A("**先说结论：%d 个城市里，%d 个公开了 220kV 主变容量，其中只有 %d 个同时给了"
          "最高负荷，才凑得出一条容载比。** 不是算不动——是主变容量和台数属于运行"
          "资料，不进公开发布口径。这份报告最有用的发现，是公开记录停在哪一步。"
          % (n_all, c220_n, r220_n))
        A("")
        A("## 公开数据覆盖率（本报告最重要的一张表）")
        A("")
        A("| 字段 | 有值城市 | 覆盖率 |")
        A("|---|---|---|")
        for c in cov:
            A("| %s | %d / %d | %.0f%% |" % (c["label"], c["have"], c["n"], c["rate"] * 100))
        A("")
        A("站数和最高负荷基本拿得到，主变容量拿不到——这条分界线，就是「看公开资料"
          "做规划」和「拿内部数据做校核」的分界线。")
        A("")

    if lang == "en":
        A("## What could be judged")
        A("")
        A("| City | Scope | Peak MW | Verdicts passed | Failed items |")
    else:
        A("## 能判的部分：逐城市事实")
        A("")
        A("只陈述，不排名。排名需要分布，而这里的样本量撑不起分布。")
        A("")
        A("| 城市 | 口径 | 最高负荷 MW | 判定 | 不通过项 |")
    A("|---|---|---|---|---|")
    for a in audits:
        bad = "、".join(r["id"] for r in a["rows"] if not r["ok"]) or "—"
        A("| %s | %s | %s | %d/%d | %s |"
          % (a["name"], a["scope"], _fmt(a["peak_mw"], 0), a["nall"] - a["nbad"],
             a["nall"], bad))
    A("")

    if lang == "en":
        A("## Why there is no ranking in this report")
    else:
        A("## 为什么这里没有排行榜")
    A("")
    if lang == "en":
        A("A rate built on 4 samples is noise, and this file is meant to be quotable. "
          "Percentages are shown below with their denominators so a reader can judge "
          "for themselves.")
    else:
        A("四个样本算出来的百分比是噪音，而这份文件是要被人引用的。所以下面每个"
          "百分比都带着分母，让读者自己判断能信到什么程度。")
    A("")
    A("| ID | 规则 | 不通过 | 判定数 | 不通过率 |")
    A("|---|---|---|---|---|")
    for r in rank:
        A("| %s | %s | %d | %d | %.0f%% |" % (r["id"], r["item"], r["bad"], r["n"],
                                              r["rate"] * 100))
    A("")

    A("## 按规模分档的中位数（含样本数，自行判断）")
    A("")
    A("| 档 | 样本 | 220kV 容载比 | 110kV 容载比 | 负荷密度 |")
    A("|---|---|---|---|---|")
    for m in med:
        A("| %s | %d | %s | %s | %s |" % (m["band"], m["n"], _fmt(m["r220"]),
                                          _fmt(m["r110"]), _fmt(m["den"])))
    A("")
    A("分档中位数在县域全域与大城市的混合样本上没有意义：全域面积含大量乡村，"
      "密度被稀释五到二十倍。这张表只能同口径内读。")
    A("")

    A("## 没有判的部分，以及为什么")
    A("")
    A("| ID | 规则 | 缺什么 |")
    A("|---|---|---|")
    for rid, it, why in NOT_JUDGEABLE:
        A("| %s | %s | %s |" % (rid, it, why))
    A("")

    A("## 两条读数注意")
    A("")
    A("- **R13 / R18 / R19 用平均站型近似。** 真实最大单站容量通常大于平均站，"
      "所以实测的 R18/R19 会比这里更低、R13 更高——**真实情况比表上更差**。")
    A("- **R01a 一律按 2 台主变/站口径。** 公开数据不给台数；若实际为 3 台，"
      "限值换成 1.8~2.1，结论可能翻转。")
    A("")
    A("- **合计 %d 条判定，%d 条不通过，%d 个城市至少挂一项。**"
      % (total_rows, total_bad, nbad_city))
    A("")
    if version:
        A("Computed with citygrid %s" % version)
    return "\n".join(L) + "\n"
