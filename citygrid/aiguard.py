# -*- coding: utf-8 -*-
"""AI 层的护栏：任何模型生成的文字，先过这三道门才允许出现。

为什么需要它
------------
这个项目的全部价值是"每个数都能复算"。语言模型恰好相反：它会把一个
看起来合理的数字写得很自信。两者放一起，唯一的活法是把模型关进笼子：

1. 模型不许产生数字 —— 所有数字由计算结果注入，事后审计文本里有没有
   白名单之外的数字；
2. 模型不许改配置 —— 它产出的规则文件必须过 schema 校验，键名与范围都锁定；
3. 模型不许自说自话 —— 同一输入跑两次，配置层面的产物必须字节一致（低温度
   + 固定提示词），不一致就拒收。

这里的函数不依赖任何模型，纯本地、可测试。
"""
import re

__all__ = [
    "ForeignNumber",
    "strip_citations",
    "numbers_in",
    "whitelist",
    "audit",
    "assert_clean",
    "check_rules",
    "RulesRejected",
]

# 条款号、标准号、规则编号、年份：这些不是"算出来的数"，不参与审计
_DASH = "[.\\-\u2014\u2013]"   # 6.2.5 / 50293-2014 / 50293—2014 都算编号
_SKIP = [
    r"IEC\s*\d{4,5}(?:[-:]\d+)*(?:\.\d+)*",
    r"IEEE\s*\d+(?:\.\d+)?",
    r"GB(?:/T)?\s*\d+(?:" + _DASH + r"\d+)*",
    r"DL(?:/T)?\s*\d+(?:" + _DASH + r"\d+)*",
    r"§\s*\d+(?:\.\d+)*",
    r"表\s*\d+(?:\.\d+)*",
    r"第\s*\d+(?:\.\d+)*\s*[条章节款项]",
    r"R\d{1,2}[a-z]?",
    r"\b(?:19|20)\d{2}\b",
]
_SKIP_RE = re.compile("|".join(_SKIP))
_NUM_RE = re.compile(r"-?\d+(?:[.,]\d+)?")


class ForeignNumber(ValueError):
    """文本里出现了白名单以外的数字。"""


class RulesRejected(ValueError):
    """模型产出的规则配置没通过 schema 校验。"""


def strip_citations(text):
    """把条款号/标准号/规则号/年份抹掉，剩下的数字才是待审计对象。"""
    return _SKIP_RE.sub(" ", text or "")


def _norm(token):
    """'1,880' -> 1880.0；'2.010' -> 2.01；'-3' -> -3.0"""
    t = token.replace(",", "")
    try:
        return round(float(t), 6)
    except ValueError:
        return None


def _decimals(token):
    t = token.replace(",", "")
    return len(t.split(".")[1]) if "." in t else 0


def numbers_in(text):
    """抽出文本里的所有数字，返回 {数值: {"d": 小数位, "raw": 原文}}。

    小数位决定容差：文本只写到两位，就按两位的舍入精度比对，
    避免"内核 32.275 排版成 32.28"被当成编造。
    """
    found = {}
    for m in _NUM_RE.finditer(strip_citations(text)):
        tok = m.group(0)
        v = _norm(tok)
        if v is None:
            continue
        d = _decimals(tok)
        if v not in found or d < found[v]["d"]:
            found[v] = {"d": d, "raw": tok}
    return found


def _walk(obj, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            _walk(k, out)
            _walk(v, out)
    elif isinstance(obj, (list, tuple, set)):
        for v in obj:
            _walk(v, out)
    elif isinstance(obj, bool):
        return
    elif isinstance(obj, (int, float)):
        out.add(round(float(obj), 6))
    elif isinstance(obj, str):
        for m in _NUM_RE.finditer(strip_citations(obj)):
            v = _norm(m.group(0))
            if v is not None:
                out.add(v)
    elif hasattr(obj, "__dict__"):
        _walk(vars(obj), out)


# 中国电网电压等级（kV）与常用标准系数：工程文本必然出现，但都不是"算出来的数"。
# 单独成表，是为了让开口子这件事可见、可审、只有这一处。
DOMAIN_CONSTANTS = (0.4, 10, 35, 66, 110, 220, 330, 500, 1000)


def whitelist(*sources, with_domain=True):
    """从计算结果、规则结果、常量里收集允许出现的数字集合。

    用法：``allow = whitelist(city, summary, issues)``
    嵌套的 dict / list / 计算对象会被递归展开；默认并入电压等级表。
    """
    raw = set()
    if with_domain:
        raw.update(DOMAIN_CONSTANTS)
    for s in sources:
        _walk(s, raw)
    return raw


def audit(text, allowed):
    """返回白名单外的数字列表 [(值, 原文片段)]，空列表表示干净。

    判定用"第 d 位舍入正不正确"：文本写了 d 位小数，就要求它确实是某个
    白名单值四舍五入到 d 位的结果（容差半个末位）。写多了位就是编精度。
    """
    bad = []
    for v, meta in numbers_in(text).items():
        tol = 0.5 * 10 ** (-meta["d"]) + 1e-9
        if not any(abs(v - w) <= tol for w in allowed):
            bad.append((v, meta["raw"]))
    return bad


def assert_clean(text, allowed, where="text"):
    """审计不过就抛异常；异常信息直接给出违规数字，便于定位与回归。"""
    bad = audit(text, allowed)
    if bad:
        detail = "，".join("%s（%g）" % (raw, v) for v, raw in bad)
        raise ForeignNumber("%s 中出现未授权的数字：%s" % (where, detail))
    return text


# ---------------- 第二道门：规则配置 schema ----------------

# 一条校验规则允许的键。新增键必须先加到这里，防止模型自由发明字段。
RULE_KEYS = {
    "id", "item", "limit", "op", "basis", "level", "unit", "advice",
}
# 比较方向只允许这几种写法，避免模型写出引擎不认的表达式
RULE_OPS = {"<=", ">=", "<", ">", "range", "bool"}


def check_rules(obj):
    """校验一份 (可能是模型生成的) 校核规则集。

    返回规范化后的列表；任何一项不合规都抛 RulesRejected，并指出第几项、
    哪个字段、错在哪。宁可整份拒收，也不让半对的规则进引擎。
    """
    if isinstance(obj, dict):
        rules = obj.get("rules")
    else:
        rules = obj
    if not isinstance(rules, list) or not rules:
        raise RulesRejected("规则集必须是非空列表")

    seen = set()
    norm = []
    for idx, r in enumerate(rules):
        if not isinstance(r, dict):
            raise RulesRejected("第 %d 项不是对象" % (idx + 1))
        extra = set(r) - RULE_KEYS
        if extra:
            raise RulesRejected("第 %d 项含未知字段：%s" % (idx + 1, "、".join(sorted(extra))))
        for key in ("id", "item", "limit", "basis"):
            if key not in r:
                raise RulesRejected("第 %d 项缺少字段 %s" % (idx + 1, key))
        rid = str(r["id"])
        if rid in seen:
            raise RulesRejected("规则编号重复：%s" % rid)
        seen.add(rid)
        op = r.get("op", "<=")
        if op not in RULE_OPS:
            raise RulesRejected("规则 %s 的比较方向 %r 不被支持" % (rid, op))
        if op != "bool":
            try:
                float(r["limit"])
            except (TypeError, ValueError):
                raise RulesRejected(
                    "规则 %s 的限值不是数字：%r" % (rid, r["limit"])) from None
        norm.append(dict(r, id=rid, op=op))
    return norm
