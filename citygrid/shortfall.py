# -*- coding: utf-8 -*-
"""未达标说明：把"没做到的"单独出一页，随交付物一起给。

和校核表、偏差披露的分工
------------------------
- 校核表（checklist.rows）：20 条逐条给结论，是**查**用的
- 偏差披露（checklist.disclose）：每条超限写清根因与补法，是**读**用的
- 这一页（shortfall）：只回答三个决策问题——差多少、补什么、**补的代价在哪一级**

第三件事是前两者都没有的。客户不关心"容载比超标"，他关心"要不要重新走立项"。
所以这一页按"代价层级"排序：先列站址级的（要重新报批），再列设备级的，
最后参数级的（改个数就完）。

为什么写代价层级而不是报价
--------------------------
同一个补法，征地条件一变，钱能差三倍，报出来的数是编的。
但"要不要重新采购设备、要不要动站址"是确定的，而它恰好决定客户要不要重新立项。
所以只定层级，不定金额——这也让这一页在任何项目上都站得住。
"""

__all__ = ["LEVEL", "LEVEL_ZH", "LEVEL_EN", "report", "counts"]

# 补偿动作落在哪一级。依据是"补这个动作要动到哪一层"，不是"难不难"。
LEVEL = {
    # 容载比只能靠加站或加主变补，等于动布点
    "R01a": "site", "R01b": "site", "R02": "site",
    # 负荷密度是核实用地口径，不是工程改动
    "R03": "param",
    # 短路电流超，换开断能力或加电抗器，都属于设备
    "R04": "equip", "R05": "equip", "R06": "equip",
    # 并列超限靠母联闭锁，是运行方式
    "R07": "param",
    # 供电半径只能靠增设开闭所
    "R08": "site",
    # 单位投资/单站造价是复核取值
    "R09": "param", "R12": "param",
    # 站数不够，加站
    "R10": "site", "R11": "site",
    # 单站带全部负荷，拆站或调容量
    "R13": "site",
    # 配变、箱变降容，换设备
    "R14": "equip", "R15": "equip",
    # 负载率靠加回路
    "R16": "equip",
    # 开闭所出线数，调规模与布点
    "R17": "site",
    # N-1 备用率不足，加站或加主变
    "R18": "site", "R19": "site",
}

LEVEL_ZH = {
    "param": ("参数级", "改一个数（阻抗、截面、口径、取值），不采购、不停电、不重新立项"),
    "equip": ("设备级", "要换或加设备（开关柜、主变、配变、出线回路），有采购周期与停电窗口，立项不动"),
    "site": ("站址级", "要动站址或布点（加站、加开闭所、改站型），要走前期与投资审批"),
}

LEVEL_EN = {
    "param": ("Parameter", "one number changes (impedance, conductor, assumption, cost basis) — "
                           "no procurement, no outage, no re-approval"),
    "equip": ("Equipment", "equipment is replaced or added (switchgear, transformer, feeder) — "
                           "procurement lead time and an outage window, but the approval stays"),
    "site": ("Site", "siting or substation layout changes (a new station, a new switching station, "
                     "a different station type) — permitting and investment approval follow"),
}

_ORDER = {"site": 0, "equip": 1, "param": 2}

# 这几项没有物理补法：容量下限被 N-1 锁死，减容不可行，只能披露。
# 单独标出来，是因为"补不了"本身就是要告诉客户的信息，不能含糊成"改进建议"。
NONFIX = {
    "R01a": ("无物理补法——容载比下限由 N-1 锁死，减容不可行；须在设计说明中逐项披露，"
             "待负荷增长到容量匹配水平后自然回到区间内",
             "no physical fix — the capacity floor is set by N-1, so cutting capacity is not "
             "an option; disclose it item by item and it returns to band once load catches up"),
    "R01b": ("无物理补法——3 台主变站型下限由 N-1 锁死；须在设计说明中逐项披露",
             "no physical fix — the 3-transformer floor is set by N-1; disclose it item by item"),
}


def _fmt(v):
    if v is None:
        return "—"
    if isinstance(v, float):
        return "%.4g" % v
    return str(v)


def _gap(r, en=False):
    v, lo, hi = r.get("value"), r.get("min"), r.get("max")
    if v is None:
        return "not computed" if en else "未计算"
    if lo is not None and v < lo:
        if en:
            return "below the floor by %.3g" % (lo - v)
        return "低于下限，差 %.3g" % (lo - v)
    if hi is not None and v > hi:
        if en:
            return "over the ceiling by %.3g" % (v - hi)
        return "超过上限，超 %.3g" % (v - hi)
    return "—"


def counts(city, results=None):
    """(适用, 未通过, 硬性, 提示, 参考) —— 一句话说清这方案的状态。"""
    from . import check as _ck
    rows = results if results is not None else _ck.run(city)
    bad = [r for r in rows if not r["ok"]]
    return (len(rows), len(bad),
            sum(1 for r in bad if r["level"] == "error"),
            sum(1 for r in bad if r["level"] == "warn"),
            sum(1 for r in bad if r["level"] == "info"))


def report(city, results=None, project="", lang="zh", version=None):
    """一页未达标说明。中文给设计院看细节，英文给海外客户看判断。"""
    from . import check as _ck
    from . import __version__
    import citygrid.reply as _rp

    en = lang == "en"
    rows = results if results is not None else _ck.run(city)
    bad = [r for r in rows if not r["ok"]]
    bad.sort(key=lambda r: (_ORDER.get(LEVEL.get(r["id"], "param"), 9), r["id"]))
    ver = version or __version__
    name = project or (city.c.get("name", "") if hasattr(city, "c") else "")
    total, nbad, hard, soft, info = counts(city, rows)

    if en:
        import re as _re
        # 中文项目名不进英文页：客户看不懂，还会怀疑整份文件是翻的
        show = name if name and not _re.search(r"[\u4e00-\u9fff]", name) else ""
        L = ["# What this design does not meet", ""]
        L.append("Computed with citygrid %s%s" % (ver, (" · project: %s" % show) if show else ""))
        L.append("")
        if not bad:
            L.append("**All %d applicable checks passed.** No deviation to disclose, "
                     "nothing to compensate. That is the whole page — there is nothing behind it." % total)
            return "\n".join(L) + "\n"
        L.append("**%d of %d applicable checks did not pass** (%d hard, %d advisory, %d informational). "
                 "Each one below says how far off it is, what fixes it, and which cost tier "
                 "the fix sits in — the tier, not the money, is what decides whether the design "
                 "has to go back through approval." % (nbad, total, hard, soft, info))
        L.append("")
        L.append("| Check | Limit | This design | Off by | What fixes it | Cost tier |")
        L.append("|---|---|---|---|---|---|")
        for r in bad:
            tier = LEVEL.get(r["id"], "param")
            fix = NONFIX[r["id"]][1] if r["id"] in NONFIX else (
                _rp.ADVICE_EN.get(r["id"], "").strip() or "—")
            L.append("| %s (%s) | %s | %s | %s | %s | **%s** |" % (
                _rp.ITEM_EN.get(r["id"], r["item"]), r["id"],
                r.get("limit") or "—", _fmt(r.get("value")), _gap(r, en=True),
                fix, LEVEL_EN[tier][0]))
        L.append("")
        L.append("## What the three tiers mean")
        L.append("")
        for k in ("site", "equip", "param"):
            L.append("- **%s** — %s" % (LEVEL_EN[k][0], LEVEL_EN[k][1]))
        L.append("")
        L.append("## Position")
        L.append("")
        L.append("No dollar figure is quoted on purpose: the same fix can differ threefold with "
                 "site and corridor conditions, and the number would be invented. The tier is not "
                 "invented, and the tier is what decides the approval path.")
        L.append("")
        L.append("These items are on their own page rather than buried in the check sheet for one "
                 "reason: a finding you meet after delivery is a defect, the same finding told to "
                 "you before payment is a decision. I do not make that decision for you.")
        return "\n".join(L) + "\n"

    # 披露文本按 check.run 的顺序单遍生成，所以按位置对齐最稳——
    # 文本里的中文名是手写的，和 rules.json 的 item 不完全一致，按名字查会漏。
    from .checklist import disclose as _detail
    detail = {}
    if results is None:
        r0 = [x for x in _ck.run(city) if not x["ok"]]
        for rr, dd in zip(r0, _detail(city)):
            detail[rr["id"]] = dd[2]
    _GENERIC = "该指标偏离规范区间"

    L = ["# 未达标说明", ""]
    L.append("计算版本：citygrid %s%s" % (ver, ("　·　项目：%s" % name) if name else ""))
    L.append("")
    if not bad:
        L.append("**本算例适用的 %d 项全部通过。** 没有偏离要披露，也没有补偿要算。"
                 "这一页就是全部——背后没有别的东西。" % total)
        return "\n".join(L) + "\n"
    L.append("**%d 项未通过**（硬性 %d、提示 %d、参考 %d），本算例适用 %d 项。"
             "下面每一项写清三件事：差多少、靠什么补、补的代价在哪一级。"
             "排序按代价层级来——先看要动站址的，再看换设备的，最后一档只是改个数。"
             % (nbad, hard, soft, info, total))
    L.append("")

    n = 0
    for r in bad:
        n += 1
        tier = LEVEL.get(r["id"], "param")
        L.append("## %d. %s（%s）　%s　【%s】" % (
            n, r["item"], r["id"], r.get("limit") or "—", LEVEL_ZH[tier][0]))
        L.append("")
        L.append("本方案 **%s**，%s。" % (_fmt(r.get("value")), _gap(r)))
        L.append("")
        if r["id"] in NONFIX:
            L.append("补偿动作：" + NONFIX[r["id"]][0] + "。")
            L.append("")
        txt = detail.get(r["id"], "")
        if txt and _GENERIC not in txt:
            L.append(txt)
            L.append("")
        elif r.get("advice"):
            # 通用模板没有信息量，退回到规则库写的具体补法
            L.append("补偿动作：" + r["advice"].strip() + "。")
            L.append("")
        L.append("依 " + r.get("basis", "") + "。")
        L.append("")

    L.append("## 三档代价分别意味着什么")
    L.append("")
    for k in ("site", "equip", "param"):
        L.append("- **%s** —— %s" % (LEVEL_ZH[k][0], LEVEL_ZH[k][1]))
    L.append("")
    L.append("## 立场")
    L.append("")
    L.append("不报金额。同一个补法，征地与走廊条件一变，钱能差三倍，报出来的数字是编的。"
             "不编的是每一项落在哪一级——而这一级恰好决定方案要不要重新走立项。")
    L.append("")
    L.append("这些项单独成页而不是埋在校核表里，只为一件事：交付之后才知道的问题叫缺陷，"
             "付款之前告诉你的一样的问题叫决定。这个决定我不替你做。")
    return "\n".join(L) + "\n"
