# -*- coding: utf-8 -*-
"""给客户的邮件草稿：把校核结果变成一封能直接发出去的信。

为什么这件小事值得一个模块
--------------------------
交付里最容易丢分的不是数字，是"怎么把数字说给客户"。自己写邮件时人会不自觉地
软化——"基本没问题"、"应该能过"、"稍微超一点"。这些词在工程交付里是负债。

这个模块只做一件事：用固定结构把那封信搭出来，数字全部来自实算，
措辞里不放形容词。剩下的人只改称呼和项目名。

结构（中英一致）：
    Subject      结论 + 数量，客户一眼知道要不要打开
    Opening      一句话结论
    Checked      查了什么、按哪套标准
    Attention    要处理的事，逐条给"是什么 / 为什么要管 / 建议怎么改"
    Need         还需要客户给什么
    Verify       三条命令，让客户自己复核
    Closing      署名

所有数字由调用方传入的校核结果注入，写完之后过一次数字审计。
"""
from . import check as ck
from . import aiguard as guard

__all__ = ["draft", "consequence"]

# 每条规则"卡住意味着什么"——中英各一份，措辞克制，不写"严重""致命"
_CONSEQ = {
    "R01": ("容载比决定供电裕度与投资摊薄，偏离区间要说明理由。",
            "Loadability ratio decides both reserve margin and how thinly the investment is spread."),
    "R02": ("容载比决定供电裕度与投资摊薄，偏离区间要说明理由。",
            "Loadability ratio decides both reserve margin and how thinly the investment is spread."),
    "R03": ("负荷密度是分区归类的输入，偏离会影响站数而非单条结论。",
            "Load density drives zoning, so a deviation moves substation counts rather than one line."),
    "R04": ("短路电流决定开关设备与导体的选型档位。",
            "Short-circuit current sets the rating class of switchgear and conductors."),
    "R05": ("短路电流决定开关设备与导体的选型档位。",
            "Short-circuit current sets the rating class of switchgear and conductors."),
    "R06": ("短路电流决定开关设备与导体的选型档位。",
            "Short-circuit current sets the rating class of switchgear and conductors."),
    "R07": ("短路电流决定开关设备与导体的选型档位。",
            "Short-circuit current sets the rating class of switchgear and conductors."),
    "R08": ("供电半径影响电压质量与线损，放宽会压低站数。",
            "Supply radius affects voltage quality and losses; relaxing it reduces substation count."),
    "R09": ("单位投资是横向比较口径，偏离说明样本不同而非算错。",
            "Unit cost is a comparison basis; a deviation usually means a different sample."),
    "R11": ("单站造价偏离样本区间，多为询价口径差异。",
            "Station cost outside the sample band is usually a pricing basis difference."),
    "R12": ("单站造价偏离样本区间，多为询价口径差异。",
            "Station cost outside the sample band is usually a pricing basis difference."),
    "R14": ("配变单台容量上限是运维与消防口径，属选型约束。",
            "Unit transformer size limits come from O&M and fire-safety practice."),
    "R15": ("配变单台容量上限是运维与消防口径，属选型约束。",
            "Unit transformer size limits come from O&M and fire-safety practice."),
}
_GEN = ("该条偏离的是配置与条文区间的匹配，改方案不改算法。",
        "The deviation is between the configuration and the code band, not in the calculation.")

# 规则名与建议的英文版。中文在 rules.json 里，这里只补英文，不改规则库——
# 规则库是给中国人看的条文对照，邮件是给客户看的。
ITEM_EN = {
    "R01a": "220 kV loadability ratio (2 transformers per station)",
    "R01b": "220 kV loadability ratio (3 transformers per station)",
    "R02": "110 kV loadability ratio",
    "R03": "Load density",
    "R04": "220 kV bus short-circuit current",
    "R05": "110 kV bus short-circuit current",
    "R06": "10 kV bus short-circuit current (split bus)",
    "R07": "10 kV bus short-circuit current (bus-tied)",
    "R08": "10 kV supply radius",
    "R09": "Unit investment",
    "R10": "220 kV substation count (N-1)",
    "R11": "110 kV substation count (N-1)",
    "R12": "220 kV station cost per MVA",
    "R13": "Load share on a single station",
    "R14": "Unit transformer size, distribution room",
    "R15": "Unit transformer size, kiosk",
    "R16": "10 kV feeder loading",
    "R17": "Feeders per switching station",
    "R18": "220 kV station-level N-1 reserve",
    "R19": "110 kV station-level N-1 reserve",
}

ADVICE_EN = {
    "R01a": "disclose it in the design note; do not cut capacity, the lower bound is set by N-1",
    "R01b": "disclose it in the design note; do not cut capacity",
    "R02": "adjust the 110 kV substation count or the load share it carries",
    "R03": "recheck the zoning; a density deviation moves substation counts, not one line",
    "R04": "raise the breaking capacity to 50 kA, or add a current-limiting reactor / split operation",
    "R05": "raise the breaking capacity or add a current-limiting reactor",
    "R06": "raise transformer impedance, or drop the direct 10 kV feeders from the 220 kV station",
    "R07": "keep the bus section open and interlock the tie; bus-tied operation is limited to 20 kA",
    "R08": "add a 10 kV substation or shorten the feeder route",
    "R09": "recheck the cost basis against a comparable sample",
    "R10": "add a 220 kV substation",
    "R11": "add a 110 kV substation",
    "R12": "recheck equipment quotations and civil works norms",
    "R13": "cap the load per station, or add a station",
    "R14": "reduce to 800 kVA and add distribution rooms to keep total capacity",
    "R15": "move to a distribution room above 630 kVA",
    "R16": "split the feeder or add a 10 kV outlet",
    "R17": "adjust the switching station layout",
    "R18": "keep the station-level N-1 reserve at or above 1.0",
    "R19": "keep the station-level N-1 reserve at or above 1.0",
}

_LABEL = {
    "en": {"subject": "Grid compliance check — {n} items, {e} to address",
           "opening": "Result first: {p} of {n} checks pass. {e} need a decision before the next stage.",
           "checked": "What was checked",
           "std": "Standard set: {std}; {n} rules, each carrying its clause reference.",
           "attention": "What needs your attention",
           "need": "Notes on the informational items",
           "verify": "How to verify this yourself",
           "closing": "Every number above comes from one JSON input and can be re-run. "
                      "If any figure does not reconcile on your side, tell me which one and I will trace it.",
           "val": "measured {v}, limit {lim}"},
    "zh": {"subject": "电网校核结果 — {n} 项，{e} 项待处理",
           "opening": "先说结论：{n} 项校核通过 {p} 项，{e} 项需要在下一阶段前定夺。",
           "checked": "查了什么",
           "std": "依据：{std}，共 {n} 条规则，每条带条文出处。",
           "attention": "需要你处理的事",
           "need": "提示项说明",
           "verify": "你可以这样复核",
           "closing": "上面每个数都来自同一份 JSON 输入，可以重跑。"
                      "你那边对不上的数，告诉我是哪个，我来追。",
           "val": "实测 {v}，限值 {lim}"},
}


def consequence(rid, lang="en"):
    key = str(rid)[:3]
    zh, en = _CONSEQ.get(key, _GEN)
    return en if lang == "en" else zh


def _fmt(v):
    if v is None:
        return "—"
    if isinstance(v, (int, float)):
        return "%.2f" % v
    return str(v)


def draft(city, issues, summary=None, lang="en", project="", standard="GB/T 50293 / DL/T 599",
          sender="", limit=3, tests=None):
    """生成邮件草稿（纯文本）。``lang`` 取 ``en`` 或 ``zh``。

    ``limit`` 控制展开几条待处理项——邮件不该比报告长，其余指到附件。
    ``tests`` 只在明确给出时才写进信里；测试数不是算出来的数，不凭空写，
    写了就必须准（调用方传实际值，否则审计会拦）。
    """
    L = _LABEL.get(lang, _LABEL["en"])
    sm = summary or ck.summary(issues)
    proj = project or getattr(city, "name", "") or ""

    order = {"error": 0, "warn": 1, "info": 2}
    bad = sorted([i for i in issues if not i["ok"]],
                 key=lambda i: order.get(i.get("level"), 3))

    out = []
    out.append("Subject: " + L["subject"].format(n=sm["total"], e=sm["fail"]))
    out.append("")
    out.append(L["opening"].format(p=sm["pass"], n=sm["total"], e=sm["fail"]))
    out.append("")
    out.append("## " + L["checked"])
    out.append(L["std"].format(std=standard, n=sm["total"]))
    if proj:
        out.append(("Project: %s" % proj) if lang == "en" else ("项目：%s" % proj))
    out.append("")

    if bad:
        out.append("## " + L["attention"])
        for i in bad[:limit]:
            out.append("")
            name = ITEM_EN.get(i["id"], i["item"]) if lang == "en" else i["item"]
            out.append("- **%s %s** — %s" % (
                i["id"], name, L["val"].format(v=_fmt(i["value"]), lim=i["limit"])))
            out.append("  " + consequence(i["id"], lang))
            if lang == "en":
                adv = ADVICE_EN.get(i["id"], "review the configuration against the clause")
            else:
                adv = i["advice"].rstrip("。")
            out.append("  " + (("Suggested: " if lang == "en" else "建议：") + adv))
        if len(bad) > limit:
            out.append("")
            out.append(("- The remaining %d items are in the attached table, each with its clause."
                        if lang == "en" else "- 其余 %d 项在附表里，逐条带条文号。") % (len(bad) - limit))
        out.append("")

    need = [i for i in bad if i.get("level") == "info"]
    if need:
        out.append("## " + L["need"])
        for i in need:
            if lang == "en":
                out.append("- %s: %s" % (ITEM_EN.get(i["id"], i["item"]),
                                         ADVICE_EN.get(i["id"], "informational only")))
            else:
                out.append("- %s：%s" % (i["item"], i["advice"].rstrip("。")))
        out.append("")

    out.append("## " + L["verify"])
    out.append("```")
    suite = ("# %d tests" % tests) if tests else ("# full suite")
    out.append("python3 -m pytest citygrid/tests -q        " + suite)
    out.append("python3 -m citygrid check -c <input>.json  # same numbers as above")
    out.append('python3 -m citygrid ask "<indicator>"      # clause text and file:line')
    out.append("```")
    out.append("")
    out.append(L["closing"])
    if sender:
        out.append("")
        out.append(("— " if lang == "en" else "—— ") + sender)

    text = "\n".join(out)
    # 信里的每个数字都必须能追到计算结果；追不到就不许发出去
    extra = {"tests": tests} if tests else None
    guard.assert_clean(text, guard.whitelist(city, issues, sm, extra), where="邮件草稿")
    return text
