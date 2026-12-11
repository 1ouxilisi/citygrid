# -*- coding: utf-8 -*-
"""脏表体检：客户发来的 Excel，先出映射报告，不静默猜。

为什么单独做一个模块
--------------------
真实订单里最耗时的不是算，是"这张表到底哪列是容量、哪列是阻抗电压"。
一张十年没人敢改的表，列名可能是 `主变容量(MVA)`、`Se`、`变压器额定容量`，
单位混在列名里、或者在第二行、或者根本没有。

处理原则只有一条：**允许猜，但必须把猜的把握写在脸上**。
高置信度的列给出映射，低置信度的列一律进"待确认"，
绝不自动填进模板——填错了比不填更贵，而且客户不会当场发现。

这个模块不联网、不调模型，纯靠列名与值的形态打分，所以结果稳定可复现；
将来接模型时，它产出的报告正好是模型要读的上下文。
"""
import os
import re

__all__ = ["FIELDS", "read_table", "guess", "report", "scan"]

# 目标字段：别名（列名命中）+ 合理量级（值域命中）+ 单位线索
# 量级区间只用于加分与警示，不作为硬性拒绝——现场的表什么怪值都有。
FIELDS = {
    "bus":        {"label": "母线 / 节点", "label_en": "Bus / node",     "aliases": ["母线", "节点", "bus", "node", "母线名", "设备名"],
                   "unit": None, "range": None, "kind": "text"},
    "voltage_kv": {"label": "电压等级 (kV)", "label_en": "Voltage level (kV)",   "aliases": ["电压", "kv", "voltage", "额定电压", "电压等级", "un"],
                   "unit": "kV", "range": (0.1, 1000), "kind": "num"},
    "sk_mva":     {"label": "系统短路容量 (MVA)", "label_en": "System short-circuit capacity (MVA)", "aliases": ["短路容量", "sk", "ssc", "s\"k", "sck", "系统容量", "psc", "s_k"],
                   "unit": "MVA", "range": (1, 100000), "kind": "num"},
    "mva":        {"label": "变压器容量 (MVA)", "label_en": "Transformer rating (MVA)", "aliases": ["容量", "mva", "sr", "se", "sn", "额定容量", "变压器容量", "kva"],
                   "unit": "MVA", "range": (0.1, 2000), "kind": "num"},
    "uk_pct":     {"label": "阻抗电压 uk (%)", "label_en": "Impedance voltage uk (%)", "aliases": ["阻抗电压", "uk", "ukr", "短路阻抗", "阻抗", "z%"],
                   "unit": "%", "range": (0.5, 30), "kind": "num"},
    "pkr_kw":     {"label": "负载损耗 (kW)", "label_en": "Load loss (kW)",   "aliases": ["负载损耗", "pkr", "pk", "铜损", "短路损耗"],
                   "unit": "kW", "range": (1, 5000), "kind": "num"},
    "length_km":  {"label": "线路长度 (km)", "label_en": "Line length (km)",   "aliases": ["长度", "km", "length", "线路长度", "l"],
                   "unit": "km", "range": (0.001, 500), "kind": "num"},
    "r_ohm":      {"label": "电阻 (Ω)", "label_en": "Resistance (Ω)",        "aliases": ["电阻", "r", "r1", "正序电阻"],
                   "unit": "Ω", "range": (0.0001, 100), "kind": "num"},
    "x_ohm":      {"label": "电抗 (Ω)", "label_en": "Reactance (Ω)",        "aliases": ["电抗", "x", "x1", "正序电抗"],
                   "unit": "Ω", "range": (0.0001, 100), "kind": "num"},
    "section_mm2": {"label": "导体截面 (mm²)", "label_en": "Conductor section (mm²)", "aliases": ["截面", "mm2", "mm²", "section", "s", "线径"],
                    "unit": "mm2", "range": (10, 2000), "kind": "num"},
    "ik_ka":      {"label": "短路电流 (kA)", "label_en": "Short-circuit current (kA)",   "aliases": ["短路电流", "ik", "i\"k", "ik''", "ka", "故障电流"],
                   "unit": "kA", "range": (0.01, 200), "kind": "num"},
    "count":      {"label": "台数 / 回数", "label_en": "Count (units / circuits)",     "aliases": ["台数", "回数", "数量", "count", "n", "台", "条"],
                   "unit": None, "range": (1, 200), "kind": "num"},
}

_KV_HINT = re.compile(r"kv|千伏", re.I)
_V_HINT = re.compile(r"\bv\b|伏", re.I)


def _norm(s):
    return re.sub(r"[\s_\-()（）\[\]【】:：/]", "", str(s or "")).strip().lower()


# 拉丁列名按词边界比对：单字母别名（r/x/n/s/l）只能整词命中，
# 否则 "Parameter" 会因为含一个 r 被判成"电阻"——英文客户给的表全是英文列名。
_WORD = re.compile(r"[a-z0-9]+")
_CJK = re.compile(r"[\u4e00-\u9fff]")

# 纯泛用列名：不含字段语义，整列跳过，免得沾上一个字母就乱命中
_STOP = {
    "parameter", "value", "name", "unit", "units", "comment", "note", "remark",
    "desc", "description", "index", "item", "no", "type", "id", "label", "title",
}


def _tokens(s):
    return _WORD.findall(str(s or "").lower())


def _is_cjk(alias):
    return bool(_CJK.search(alias))


def read_table(path, max_rows=40):
    """读一张 xlsx / csv，返回 {sheet: [[行单元格...], ...]}。只读前 max_rows 行。"""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".csv", ".txt"):
        import csv
        rows = []
        with open(path, encoding="utf-8-sig", newline="") as f:
            for i, row in enumerate(csv.reader(f)):
                if i >= max_rows:
                    break
                rows.append(row)
        return {os.path.basename(path): rows}

    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True, read_only=True)
    out = {}
    for ws in wb.worksheets:
        rows = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i >= max_rows:
                break
            rows.append(list(row))
        if any(any(c is not None and str(c).strip() for c in r) for r in rows):
            out[ws.title] = rows
    wb.close()
    return out


def _header_row(rows):
    """找表头行。

    真实表格第一行常常是标题（一个单元格跨列写着"XX计算表（2016版）"），
    真表头在第二三行。判据是"这一行铺开的列数接近整表最大列数，且以文字为主"——
    标题行只有一两个单元格，天然被排除。
    """
    width = max((sum(1 for c in r if c is not None and str(c).strip())
                 for r in rows[:8]), default=0)
    for idx, row in enumerate(rows[:8]):
        vals = [c for c in row if c is not None and str(c).strip()]
        if len(vals) < 2 or len(vals) < width * 0.6:
            continue
        texty = sum(1 for v in vals if not _is_num(v))
        if texty >= max(1, len(vals) // 2):
            return idx
    return 0


def _is_num(v):
    if isinstance(v, (int, float)):
        return True
    try:
        float(str(v).replace(",", "").strip())
        return True
    except (TypeError, ValueError):
        return False


def _values(rows, hdr, col):
    out = []
    for row in rows[hdr + 1:]:
        if col < len(row):
            v = row[col]
            if v is not None and str(v).strip():
                out.append(v)
    return out


def guess(name, values, en=False):
    """一列 -> (字段, 置信度 H/M/L, 依据列表, 警示列表)。纯规则，无随机。"""
    def T(zh, es):
        return es if en else zh
    nn = _norm(name)
    toks = _tokens(name)
    best, score, why = None, 0, []

    # 整列都是泛用词（Parameter / Value / Name）：没有字段语义，直接不猜
    if toks and all(t in _STOP for t in toks):
        return None, "L", [], [T("列名是泛用词，不具字段语义，请人工指定",
              "generic column name, no field semantics — assign it by hand")]

    for key, f in FIELDS.items():
        for alias in f["aliases"]:
            a = _norm(alias)
            if not a:
                continue
            if _is_cjk(a):
                if a not in nn:
                    continue
                s = 2 + min(len(a), 6) // 2
                if nn.startswith(a) or nn.endswith(a):
                    s += 1
            else:
                # 拉丁别名：短别名必须整词命中，长别名可整词或前缀
                if len(a) <= 2:
                    if a not in toks:
                        continue
                    s = 2
                else:
                    hit_tok = [t for t in toks if t == a or t.startswith(a)]
                    if not (hit_tok or a in nn):
                        continue
                    s = 2 + min(len(a), 6) // 2
                    if nn.startswith(a) or nn.endswith(a):
                        s += 1
            if s > score:
                best, score, why = key, s, [T("列名命中「%s」" % alias, "column name matches \u201c%s\u201d" % alias)]

    # 值形态加分：全数值、量级落在字段合理区间
    nums = [float(str(v).replace(",", "")) for v in values if _is_num(v)]
    if best and nums:
        lo, hi = FIELDS[best]["range"] or (None, None)
        if lo is not None and all(lo <= n <= hi for n in nums):
            score += 2
            why.append(T("取值落在该字段的常见量级", "values fall in the usual range"))
        elif lo is not None:
            score -= 1
            why.append(T("有取值超出该字段常见量级，需核对单位",
                         "some values are outside the usual range — check the unit"))
    if best and not nums and values and FIELDS[best]["kind"] == "text":
        # 文字型字段拿不到值域加分，否则母线/节点这类列永远停在"待确认"
        score += 3
        why.append(T("文字型字段，取值确实是文字",
                     "text field, and the values are indeed text"))

    if score >= 6:
        conf = "H"
    elif score >= 3:
        conf = "M"
    else:
        conf = "L"

    warn = []
    if not nums and FIELDS.get(best or "", {}).get("kind") == "num":
        warn.append(T("该列不是纯数值，可能有单位或空值混在单元格里",
                      "not purely numeric — units or blanks may be mixed into the cells"))
    if best == "voltage_kv" and nums and max(nums) > 1000 and not _KV_HINT.search(str(name)):
        warn.append(T("量级像伏特(V)而非千伏(kV)，单位可能差 1000 倍",
                      "magnitude looks like volts, not kV — the unit may be off by 1000"))
    if best is None:
        warn.append(T("未能匹配任何已知字段", "no known field matched"))
    elif conf != "H" and not warn:
        warn.append(T("列名对上了「%s」，但取值形态不足以确认，需人工看一眼"
                      % FIELDS[best]["label"],
                      "the name points to %s, but the values don't confirm it — worth a look"
                      % FIELDS[best]["label_en"]))
    return best, conf, why, warn


def scan(rows, en=False):
    """一张表 -> 每列的判定结果。"""
    if not rows:
        return {"header": 0, "cols": []}
    hdr = _header_row(rows)
    width = max((len(r) for r in rows), default=0)
    cols = []
    for c in range(width):
        name = rows[hdr][c] if c < len(rows[hdr]) else ""
        vals = _values(rows, hdr, c)
        if not str(name or "").strip() and not vals:
            continue
        field, conf, why, warn = guess(name, vals, en=en)
        cols.append({
            "col": c + 1, "name": str(name or "").strip(), "samples": vals[:3],
            "n": len(vals), "field": field, "conf": conf, "why": why, "warn": warn,
        })
    return {"header": hdr, "cols": cols}


def _fmt_samples(vals):
    out = []
    for v in vals:
        s = ("%.6g" % v) if isinstance(v, float) else str(v)
        out.append(s if len(s) <= 14 else s[:14] + "…")
    return " / ".join(out) if out else "—"


def report(path, max_rows=40, en=False):
    """整份文件 -> markdown 报告。低置信度列一律进"待确认"，不给自动映射。"""
    from . import __version__
    tables = read_table(path, max_rows=max_rows)
    base = os.path.basename(path)
    if en:
        lines = ["# Input sheet health check: %s" % base, ""]
        lines.append("Generated with citygrid %s · file: `%s` · first %d rows read"
                     % (__version__, base, max_rows))
        lines.append("")
        lines.append("Only column names and value shapes are looked at; nothing is guessed. "
                     "**Low-confidence columns are never auto-mapped** — confirm them by hand "
                     "before filling the template. Numbers and names are quoted exactly as they "
                     "appear, with no conversion.")
    else:
        lines = ["# 输入表体检：%s" % base, ""]
        lines.append("生成：citygrid %s　·　文件：`%s`　·　只读前 %d 行"
                     % (__version__, base, max_rows))
        lines.append("")
        lines.append("只看列名与取值形态，不猜内容。**置信度低的列不会自动映射**，"
                     "请人工确认后再填模板。数字与列名都按原样引用，不做任何换算。")
    lines.append("")

    blank = "(blank)" if en else "(空)"
    total_h = total_m = total_l = 0
    for sheet, rows in tables.items():
        res = scan(rows, en=en)
        cols = res["cols"]
        if not cols:
            continue
        if en:
            lines.append("## %s (header on row %d, %d columns)"
                         % (sheet, res["header"] + 1, len(cols)))
            lines.append("")
            lines.append("| Col | Column name | Sample values | Mapped field | Confidence | Evidence |")
        else:
            lines.append("## %s（表头在第 %d 行，共 %d 列）" % (sheet, res["header"] + 1, len(cols)))
            lines.append("")
            lines.append("| 列 | 列名 | 样例值 | 判为字段 | 置信度 | 依据 |")
        lines.append("|---|---|---|---|---|---|")
        for c in cols:
            if c["field"]:
                f = FIELDS[c["field"]]
                label = f["label_en"] if en else f["label"]
            else:
                label = "—"
            lines.append("| %d | %s | %s | %s | %s | %s |" % (
                c["col"], c["name"] or blank, _fmt_samples(c["samples"]),
                label, c["conf"], ("; ".join(c["why"]) if en else "；".join(c["why"])) or "—"))
        lines.append("")
        for c in cols:
            total_h += c["conf"] == "H"
            total_m += c["conf"] == "M"
            total_l += c["conf"] == "L"

    pend = [(s2, c) for s2, rows in tables.items()
            for c in scan(rows, en=en)["cols"] if c["conf"] != "H"]
    if pend:
        lines.append("## To confirm (%d columns)" % len(pend) if en
                     else "## 待确认（%d 列）" % len(pend))
        lines.append("")
        for s2, c in pend:
            if c["warn"]:
                note = "; ".join(c["warn"]) if en else "；".join(c["warn"])
            else:
                note = "not enough clues in the name" if en else "列名线索不足"
            if en:
                lines.append("- **%s / column %d `%s`**: %s"
                             % (s2, c["col"], c["name"] or blank, note))
            else:
                lines.append("- **%s / 第 %d 列 `%s`**：%s"
                             % (s2, c["col"], c["name"] or blank, note))
        lines.append("")
    elif en:
        lines.append("## To confirm\n\nNone. Every column maps cleanly; ready to fill the template.\n")
    else:
        lines.append("## 待确认\n\n无。所有列都能明确对应，可直接进入模板填写。\n")

    if en:
        lines.append("## Verdict")
        lines.append("")
        lines.append("High confidence %d columns, medium %d, low %d. "
                     "The medium and low ones need a human check — these are exactly the "
                     "columns that get skipped, and exactly where this kind of work goes wrong."
                     % (total_h, total_m, total_l))
    else:
        lines.append("## 结论")
        lines.append("")
        lines.append("高置信度 %d 列、中等 %d 列、低 %d 列。"
                     "中等与低置信度的列需要人工核对——这 %d 列正是这类活里最容易被跳过、"
                     "也最容易出错的部分。" % (total_h, total_m, total_l, total_m + total_l))
    return "\n".join(lines)
