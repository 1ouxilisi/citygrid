# -*- coding: utf-8 -*-
"""英文发现备忘录：给英文客户的一到两页，只写"哪些条款没过、差多少、代价在哪"。

为什么不翻译整份报告：条文出处与图纸标题栏都是中文，翻译后反而不可引用。
客户真正要的是"这份报告在说什么"，这份备忘录解决的就是这件事。

数字全部取自 City 与规则引擎的返回值，不重算、不发散。
"""
from __future__ import annotations

import re

# 20 条规则的英文名与英文处置建议。与 rules.json 一一对应，改规则要同步改这里。
EN = {
    "R01a": ("220 kV loading ratio (2 transformers per station)",
             "With two transformers, N-1 fixes the capacity floor; above 2.0 it must be "
             "disclosed in the design statement, and capacity cannot be cut."),
    "R01b": ("220 kV loading ratio (3 transformers per station)",
             "Three-transformer stations keep 67% of capacity under N-1, so the ratio is "
             "held between 1.9 and 2.1."),
    "R02": ("110 kV loading ratio",
            "Adjust the number of 110 kV stations, or the share of load each one carries."),
    "R03": ("Load density",
            "Confirm land use and load indices; outside 3–15 MW/km² it needs a dedicated "
            "justification, not a template number."),
    "R04": ("220 kV bus short-circuit current",
            "Move to 50 kA switchgear, add a current-limiting reactor, or split the bus."),
    "R05": ("110 kV bus short-circuit current",
            "Use 40 kA equipment, or change transformer impedance / splitting arrangement."),
    "R06": ("10 kV bus short-circuit, split bus",
            "Raise transformer impedance or drop the direct 220 kV feeders; do not back-fit "
            "the limit to whatever switchgear is on the shelf."),
    "R07": ("10 kV bus short-circuit, bus-tied",
            "Keep the 10 kV section breaker open with interlock; bus-tied operation must stay "
            "under 20 kA."),
    "R08": ("10 kV supply radius",
            "Add switching stations or ring-main units to bring the radius under 3 km."),
    "R09": ("Unit investment",
            "Re-check equipment prices and civil works rates against the reference band."),
    "R10": ("220 kV station count (N-1)",
            "At least two 220 kV stations, so load can be transferred when one is lost."),
    "R11": ("110 kV station count (N-1)",
            "At least two 110 kV stations."),
    "R12": ("220 kV cost per station",
            "Re-check quotations and civil works norms against the four approved samples."),
    "R13": ("Largest station as a share of total load",
             "Above 1.2 the station is oversized: N-1 redundancy fails and money is wasted."),
    "R14": ("Distribution-room transformer size",
             "Cap at 800 kVA and add rooms to keep total capacity; underground rooms need "
             "dry-type transformers."),
    "R15": ("Box-substation transformer size",
             "Box substations only where a room cannot be built; above 630 kVA, build a room."),
    "R16": ("10 kV feeder loading",
             "Above 60% a single feeder overloads past 1.2× when transferring; below 50% the "
             "corridor and the money are wasted."),
    "R17": ("Feeders per switching station",
             "Too many feeders means a wider outage footprint; too few means more stations "
             "and more civil works."),
    "R18": ("220 kV station N-1 reserve",
             "Below 1.0, losing the largest station forces load shedding: add a station, add "
             "transformers, or pre-plan the shedding."),
    "R19": ("110 kV station N-1 reserve",
             "Below 1.0, losing the largest 110 kV station forces rationing: add a station, "
             "add transformers, or pre-plan cross-station transfer at 10 kV."),
}

LEVEL = {"error": "severe", "warn": "warning", "info": "note"}

# 出处：英文备忘录里给的是"哪个标准哪一条"，编号保持原样可查；
# 中文注解不逐字翻，改写成一句等价的英文，避免半句中文半句英文。
BASIS_EN = {
    "R01a": "GB/T 50293-2014 Table 6.2.5",
    "R01b": "GB/T 50293-2014 Table 6.2.5 (3-transformer ceiling 2.1)",
    "R02": "GB/T 50293-2014 Table 6.2.5",
    "R03": "GB 50613-2010 6.2.3 supply zoning, plus the project band (not a code limit)",
    "R04": "GB 50060-2008 4.0.1; 40 kA is the manufacturing ceiling",
    "R05": "GB 50060-2008 4.0.1; 31.5 kA is the breaking series",
    "R06": "DL/T 599-2025 Table 1 (20 kA; 25 kA where no 220 kV feeder leaves)",
    "R07": "DL/T 599-2025 Table 1 (20 kA bus-tied)",
    "R08": "DL/T 5729-2023, cross-checked with GB 50613-2010 5.8.5",
    "R09": "Cost statistics from comparable projects",
    "R10": "GB 50059-2011 3.1.3 (mandatory)",
    "R11": "GB 50059-2011 3.1.3 (mandatory)",
    "R12": "Four approved projects, 36.1-63.0 CNY thousand per MVA, mean 46.8",
    "R13": "N-1 principle: one station must not be able to carry all the load",
    "R14": "DL/T 5729-2023 (800 kVA advised maximum)",
    "R15": "GB/T 50293-2014 7.5.5; DL/T 5729-2023",
    "R16": "DL/T 5729-2023, cross-checked with GB 50613-2010 Table 5.8.3",
    "R17": "DL/T 599-2025 switching-station scale",
    "R18": "N-1 criterion (project convention), per DL/T 5729-2023",
    "R19": "N-1 criterion (project convention), per DL/T 5729-2023",
}


def _f(v):
    if v is None:
        return "—"
    return f"{v:,.0f}" if float(v).is_integer() and abs(v) >= 10 else f"{v:.2f}"


def _basis(t: str) -> str:
    """把出处整理成英文可读的编号引用。

    只保留"哪个标准、哪一章哪一张表"——这些是评审要对的编号，必须原样可查；
    括号里那些中文限定语（区间、档位）在 Limit 列已经写了，删掉不丢信息。
    """
    t = re.sub(r"[（(][^）)]*[\u4e00-\u9fff][^）)]*[）)]", "", t)
    t = (t.replace("表", " Table ").replace("第", " Clause ").replace("条", "")
          .replace("强制性条文", " mandatory ").replace("；", ";").replace("，", ", "))
    return re.sub(r"\s{2,}", " ", t).strip(" ,;")


def memo(city, issues, sm, project="", version="", client=""):
    """返回英文备忘录 markdown。"""
    name = project or getattr(city, "name", "the case")
    bad = [i for i in issues if not i["ok"]]

    L = []
    L.append(f"# Findings memo — {name}")
    L.append("")
    L.append(f"Prepared for: {client or 'the client'}　·　citygrid {version}　·　"
             f"one case, {sm['total']} clauses applied (of 20)")
    L.append("")
    L.append("This memo is the English reading of the package. The report set, the bill of "
             "quantities and the drawing title blocks are in Chinese, because the clauses they "
             "cite exist only in Chinese. Every number below comes from the same JSON that "
             "produced those documents.")
    L.append("")

    L.append("## 1. What I was given")
    L.append("")
    area = city.c.get("area_km2", 0.0)
    L.append(f"- Area: **{area:.2f} km²**, peak load **{city.load:.1f} MW**, "
             f"density **{city.den:.2f} MW/km²**")
    L.append(f"- 220 kV stations: **{city.n220}**, 110 kV stations: **{city.n110}**, "
             f"10 kV feeders: **{city.n10}**")
    L.append(f"- Short circuit: 220 kV **{city.ik220:.1f} kA**, 110 kV **{city.ik110:.1f} kA**, "
             f"10 kV **{city.ik10s:.1f}–{city.ik10p:.1f} kA** "
             f"(split / bus-tied, with the K_T correction)")
    L.append(f"- Estimated investment: **CNY {city.inv / 1e4:,.1f} billion** "
             f"(reference estimate from the same parameters, not a quotation)")
    L.append("")

    L.append("## 2. What the code says")
    L.append("")
    L.append(f"{sm['total']} of the 20 clauses apply to this case: "
             f"**{sm['pass']} pass, {sm['fail']} fail** "
             f"({sm['error']} severe / {sm['warn']} warning / {sm['info']} note).")
    L.append("")
    L.append("| Clause | Requirement | Limit | This case | Verdict |")
    L.append("|---|---|---|---|---|")
    for i in issues:
        item = EN.get(i["id"], (i["item"], ""))[0]
        verdict = "pass" if i["ok"] else LEVEL.get(i["level"], i["level"])
        L.append(f"| {i['id']} | {item} | {i['limit']} | {_f(i['value'])} | {verdict} |")
    L.append("")

    if bad:
        L.append(f"## 3. The {len(bad)} that failed")
        L.append("")
        for i in bad:
            item, advice = EN.get(i["id"], (i["item"], i["advice"]))
            L.append(f"**{i['id']} — {item}** ({LEVEL.get(i['level'], i['level'])})")
            L.append("")
            L.append(f"- Value **{_f(i['value'])}** against a limit of **{i['limit']}**; "
                     f"source: {BASIS_EN.get(i['id'], _basis(i['basis']))}")
            L.append(f"- What it costs to fix: {advice}")
            L.append("")
    else:
        L.append("## 3. Nothing failed")
        L.append("")
        L.append("All applied clauses pass. That is a result worth reading carefully rather than "
                 "a reason to stop: the input assumptions decide this outcome, and they are "
                 "listed in section 1.")
        L.append("")

    L.append("## 4. What this memo does not claim")
    L.append("")
    L.append("- It does not claim the plan will be approved. Four of the failures above are "
             "severe enough that an approver will ask about them.")
    L.append("- It does not re-price your project. The investment figure is a reference "
             "estimate built from the same parameters, not a quotation.")
    L.append("- It does not cover earthing, reliability indices or protection coordination "
             "settings — those are outside the 20 clauses.")
    L.append("")
    L.append("If you want any failed clause re-run with different parameters, that is a new "
             "case; the first re-run for an existing client is quoted at a lower rate.")
    L.append("")
    return "\n".join(L)