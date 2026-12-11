# -*- coding: utf-8 -*-
"""把规则校核结果翻译成人能直接读的三段话。

这一层是"AI 升级"的地基，故意不用语言模型：

* 模型擅长的是把一段结构化的东西说顺，不擅长保证数字不失真；
* 这个模块证明——只要结果字典里的信息足够，纯模板就能写出客户看得懂的
  说明，而且**天然过 aiguard 审计**（因为它只引用值，不做任何计算）。

因此它有两个用途：
1. 现在就能用：``citygrid explain -c cfg.json`` 直接出一份给客户看的说明；
2. 将来接模型时，它是"正确写法"的样板：抄它的句式，只填不数。
"""
from . import check as ck

__all__ = ["consequence", "explain_issue", "explain_all"]

# 每类规则"卡在这意味着什么"。写成行业后果，不写数字——数字一律取自结果。
_CONSEQ = {
    "R01": "容载比管的是够不够和浪不浪费：低了单台主变跳闸顶不住，高了投资摊在轻载上。",
    "R02": "容载比管的是够不够和浪不浪费：低了单台主变跳闸顶不住，高了投资摊在轻载上。",
    "R03": "容载比管的是够不够和浪不浪费：低了单台主变跳闸顶不住，高了投资摊在轻载上。",
    "R04": "短路电流决定开关柜和导体的选型档位，跨过一个额定档，整站设备要重选一轮。",
    "R05": "短路电流决定开关柜和导体的选型档位，跨过一个额定档，整站设备要重选一轮。",
    "R06": "短路电流决定开关柜和导体的选型档位，跨过一个额定档，整站设备要重选一轮。",
    "R07": "短路电流决定开关柜和导体的选型档位，跨过一个额定档，整站设备要重选一轮。",
    "R11": "造价偏离样本区间，多半是询价口径或土建定额不一致，不是设计本身错了。",
    "R12": "造价偏离样本区间，多半是询价口径或土建定额不一致，不是设计本身错了。",
    "R13": "造价偏离样本区间，多半是询价口径或土建定额不一致，不是设计本身错了。",
    "R14": "配变单台容量上限是运维和消防口径，不是计算结论，属选型约束。",
    "R15": "配变单台容量上限是运维和消防口径，不是计算结论，属选型约束。",
}
_GENERIC = "这一条卡的不是算错，而是配置与条文区间对不上，改的是方案不是数。"


def _fmt(v):
    if v is None:
        return "—"
    if isinstance(v, (int, float)):
        return "%.2f" % v
    return str(v)


def consequence(rid):
    """按规则编号给出后果说明；未登记的走通用句。"""
    key = str(rid)[:3]
    return _CONSEQ.get(key, _GENERIC)


def explain_issue(i):
    """一条不通过项 -> 三段文字（现状 / 为什么在意 / 怎么改）。"""
    lines = [
        "**%s %s：%s，限值 %s**" % (i["id"], i["item"], _fmt(i["value"]), i["limit"]),
        "- 为什么在意：%s" % consequence(i["id"]),
        "- 怎么改：%s（依据 %s）" % (i["advice"].rstrip("。"), i["basis"]),
    ]
    return "\n".join(lines)


def explain_all(issues, summary=None):
    """整份校核 -> 一段可直接贴给客户的说明。

    只讲不通过的项；全通过就给一句结论。标题里的通过/不通过数取自 summary，
    同样是引用，不重算。
    """
    sm = summary or ck.summary(issues)
    bad = [i for i in issues if not i["ok"]]
    head = "规则校核共 %d 项，通过 %d 项，不通过 %d 项。" % (
        sm["total"], sm["pass"], sm["fail"])
    if not bad:
        return head + "\n\n所有受检项均在条文区间内，本版成果可直接进入下一阶段。"

    # 严重项在前，同级别保持原始顺序，便于和表格逐行对照
    order = {"error": 0, "warn": 1, "info": 2}
    bad = sorted(bad, key=lambda i: order.get(i.get("level"), 3))
    body = "\n\n".join(explain_issue(i) for i in bad)
    tail = "\n\n严重项优先处理；告警和提示可在设计说明中披露后放行，不必全部返工。"
    return head + "\n\n" + body + tail
