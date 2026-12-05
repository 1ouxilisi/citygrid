# -*- coding: utf-8 -*-
"""matrix — 全套算例 × 全部规则的符合性矩阵。

2.3.0 新增。8 个算例分别校核一次，把 8×17 的结果排成一张表：
一眼能看出"哪条规则在所有城市都过不去"（那是规则的错），
和"哪个城市在哪条上栽了"（那是方案的问题）。

评价模型好坏，看的不该是单个算例过不过，而是整张矩阵的形状。
"""
import os
import glob
import json

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

GREEN = "C6EFCE"
RED = "FFC7CE"
YELLOW = "FFEB9C"
GREY = "EDEDED"
HEAD = "1F4E79"


def collect(examples_dir):
    """跑全部算例，返回 (算例名列表, 规则列表, 结果矩阵 {case: {rid: (ok, level, value)}})。"""
    from .gen import City
    from . import check

    files = sorted(glob.glob(os.path.join(examples_dir, "*.json")))
    cases, mat = [], {}
    rule_map = {}                                  # rid -> (item, limit)，取并集
    for f in files:
        name = os.path.splitext(os.path.basename(f))[0]
        try:
            c = City(json.load(open(f, encoding="utf-8"))).compute()
            res = check.run(c)
        except Exception as e:                      # 实测对照类（只有 load_mw）会走到这里
            cases.append((name, str(e)))
            mat[name] = None
            continue
        cases.append((name, ""))
        mat[name] = {r["id"]: (r["ok"], r["level"], r["value"], r["item"]) for r in res}
        for r in res:                              # 不同站型会出现 R01a / R01b 分档，取并集
            rule_map.setdefault(r["id"], (r["item"], r.get("limit", "")))
    rules = [(rid, rule_map[rid][0], rule_map[rid][1]) for rid in sorted(rule_map)]
    return cases, rules, mat


def _border():
    s = Side(style="thin", color="BFBFBF")
    return Border(left=s, right=s, top=s, bottom=s)


def write_xlsx(cases, rules, mat, path):
    wb = Workbook()
    ws = wb.active
    ws.title = "规则符合性矩阵"

    n_case = len(cases)
    # 表头两行：第 1 行规则编号，第 2 行规则名（合并两行做行高）
    ws["A1"] = "算例"
    ws["A1"].font = Font(bold=True, color="FFFFFF", size=10)
    ws["A1"].fill = PatternFill("solid", fgColor=HEAD)
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")

    for j, (rid, item, lim) in enumerate(rules, start=2):
        c1 = ws.cell(row=1, column=j, value=rid)
        c1.font = Font(bold=True, color="FFFFFF", size=9)
        c1.fill = PatternFill("solid", fgColor=HEAD)
        c1.alignment = Alignment(horizontal="center", vertical="center", text_rotation=90)
        c2 = ws.cell(row=2, column=j, value=f"{item}\n限 {lim}" if lim else item)
        c2.font = Font(size=7)
        c2.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c2.fill = PatternFill("solid", fgColor="DDEBF7")
        ws.column_dimensions[get_column_letter(j)].width = 6.2

    ws.column_dimensions["A"].width = 24
    ws.row_dimensions[1].height = 46
    ws.row_dimensions[2].height = 58

    for i, (name, err) in enumerate(cases, start=3):
        cn = ws.cell(row=i, column=1, value=name)
        cn.font = Font(size=9, bold=True)
        cn.border = _border()
        if mat[name] is None:
            c = ws.cell(row=i, column=2,
                        value=f"不适用：{err[:40]}")
            c.font = Font(size=8, color="808080", italic=True)
            ws.merge_cells(start_row=i, start_column=2, end_row=i, end_column=1 + len(rules))
            continue
        for j, (rid, _item, _lim) in enumerate(rules, start=2):
            if rid not in mat[name]:               # 该算例不适用此规则（如单台主变站不判 R01a）
                c = ws.cell(row=i, column=j, value="—")
                c.fill = PatternFill("solid", fgColor=GREY)
                c.font = Font(size=8, color="A6A6A6")
                c.alignment = Alignment(horizontal="center", vertical="center")
                c.border = _border()
                continue
            ok, level, value, _ = mat[name][rid]
            c = ws.cell(row=i, column=j)
            if ok:
                c.value = "✓"
                c.fill = PatternFill("solid", fgColor=GREEN)
            else:
                c.value = {"error": "✗", "warn": "△", "info": "i"}.get(level, "✗")
                c.fill = PatternFill("solid", fgColor=RED if level == "error" else YELLOW)
            c.font = Font(size=9, bold=not ok)
            c.alignment = Alignment(horizontal="center", vertical="center")
            c.border = _border()

    # 统计区
    r0 = len(cases) + 4
    ws.cell(row=r0, column=1, value="统计").font = Font(bold=True, size=11)
    ws.cell(row=r0 + 1, column=1, value="算例").font = Font(size=9, bold=True)
    ws.cell(row=r0 + 1, column=2, value="不通过").font = Font(size=9, bold=True)
    ws.cell(row=r0 + 1, column=3, value="严重/告警").font = Font(size=9, bold=True)
    ws.cell(row=r0 + 1, column=4, value="通过率").font = Font(size=9, bold=True)

    rr = r0 + 2
    for name, _err in cases:
        if mat[name] is None:
            continue
        vals = list(mat[name].values())
        n = len(vals)
        bad = [v for v in vals if not v[0]]
        err = sum(1 for v in bad if v[1] == "error")
        warn = sum(1 for v in bad if v[1] == "warn")
        ws.cell(row=rr, column=1, value=name).font = Font(size=9)
        ws.cell(row=rr, column=2, value=len(bad)).font = Font(size=9)
        ws.cell(row=rr, column=3, value=f"{err} / {warn}").font = Font(size=9)
        ws.cell(row=rr, column=4, value=f"{(n-len(bad))/n*100:.0f}%").font = Font(size=9)
        rr += 1

    # 每列通过率（看哪条规则全场过不去）
    rr += 1
    ws.cell(row=rr, column=1, value="按规则：通过 / 总算例").font = Font(bold=True, size=9)
    rr += 1
    for j, (rid, item, _lim) in enumerate(rules, start=2):
        good = sum(1 for name, _e in cases if mat[name] and mat[name].get(rid, (False,))[0])
        tot = sum(1 for name, _e in cases if mat[name] and rid in mat[name])
        c = ws.cell(row=rr, column=j, value=f"{good}/{tot}")
        c.font = Font(size=8, bold=(good < tot))
        c.alignment = Alignment(horizontal="center")
        if good < tot:
            c.fill = PatternFill("solid", fgColor=YELLOW)
    ws.cell(row=rr, column=1, value="（黄色列=有算例未通过）").font = Font(size=8, italic=True, color="808080")

    # 图例
    lr = rr + 2
    ws.cell(row=lr, column=1, value="✓ 通过　△ 告警（可解释）　✗ 严重（须整改）　i 提示").font = Font(size=9)

    ws.freeze_panes = "B3"
    # 打印：横向、压到一页宽，避免列被拆到第二张纸
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A3
    ws.sheet_properties.pageSetUpPr = __import__(
        "openpyxl.worksheet.properties", fromlist=["PageSetupProperties"]
    ).PageSetupProperties(fitToPage=True)
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    wb.save(path)
    return path
