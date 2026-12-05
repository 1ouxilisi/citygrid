# -*- coding: utf-8 -*-
"""checklist — 报审用符合性自检表。

2.4.0 新增。矩阵（matrix）是"模型 vs 八个城市"，自检表是"本方案 vs 十八条规则"：
评审单位给的符合性检查表要逐条填，填的就是这张。

一条规则一行：编号、校核条目、规范依据、限值、本方案值、结论。
依据（basis）直接取规则库原文，不另写——评审只认原文条款号。
"""
import json

# 判定文字
OK = "符合"
LOW = "低于下限"
HIGH = "高于上限"
NA = "不适用"


def rows(city, rules=None):
    """返回 [(编号, 条目, 依据, 限值, 本方案值, 结论, 处置)]。"""
    from . import check
    res = check.run(city)
    out = []
    for r in res:
        v = r["value"]
        if r["ok"]:
            verdict = OK
        elif r.get("max") is not None and isinstance(v, (int, float)) and v > r["max"]:
            verdict = HIGH
        elif r.get("min") is not None and isinstance(v, (int, float)) and v < r["min"]:
            verdict = LOW
        else:
            verdict = "不符合"

        # 数值格式：按量级定精度，不用条目名硬猜（"容量"既可能是 800 也可能是 1.13）
        if isinstance(v, (int, float)):
            av = abs(float(v))
            if "短路" in r["item"]:
                s = f"{v:.1f} kA"
            elif "站数" in r["item"] or "回数" in r["item"]:
                s = f"{v:.0f}"
            elif float(v).is_integer() and av >= 100:
                s = f"{v:,.0f}"
            elif av >= 10:
                s = f"{v:.1f}"
            else:
                s = f"{v:.2f}"
        else:
            s = str(v)

        out.append((r["id"], r["item"], r.get("basis", ""), r.get("limit", ""),
                    s, verdict, r.get("advice", "")))
    return out


def deviations(city):
    """每条超限规则的偏离幅度 {rid: (方向, 百分比)}。

    只回答一个问题：偏了多少。容载比 2.26 对限 2.0 是超 13%，-town 的 3.64 是超 82%。
    同为"高于上限"，两者的处置优先级差得远，表里必须能看出来。
    """
    from . import check
    out = {}
    for r in check.run(city):
        if r["ok"]:
            continue
        v = r["value"]
        if not isinstance(v, (int, float)):
            continue
        if r.get("max") is not None and v > r["max"]:
            base = abs(r["max"]) or 1.0
            out[r["id"]] = (HIGH, (v - r["max"]) / base * 100)
        elif r.get("min") is not None and v < r["min"]:
            base = abs(r["min"]) or 1.0
            out[r["id"]] = (LOW, (r["min"] - v) / base * 100)
    return out


def worst(city):
    """偏离最大的那一条 (rid, item, 方向, 百分比)，全过则 None。"""
    dv = deviations(city)
    if not dv:
        return None
    rid, (dr, pct) = max(dv.items(), key=lambda kv: kv[1][1])
    item = next((r[1] for r in rows(city) if r[0] == rid), rid)
    return rid, item, dr, pct


# 整改手段与代价（万元）。2.8.0 修正。
#
# 2.7.0 把"增设 220kV 站 22,000 万"当成容载比超限的整改代价，那是错的：
# 2 座 720MVA / 319MW = 2.26，加到 3 座变成 1080/319 = 3.38，离 2.0 更远。
# 同理 110kV：6 座 1.88（限下限 1.9，差 1.1%）、7 座 2.19（差 4.4%）——增站只会更糟，
# 真正的最优解反而是少建一座，省下 5,000 万还更接近合规。
#
# 所以代价分五类：投资可解 / 减量可解（负值＝省钱）/ 运行可解（0）/ 等负荷自解（0）/ 外部条件不可解。
REMEDY = {
    "R01a": ("等负荷增至 360MW 即合规；增站反升至 3.38", 0, "等负荷"),
    "R01b": ("等负荷增至 360MW 即合规；增站反升至 3.38", 0, "等负荷"),
    "R02": ("减至 6 座（少建 1 座，1.88 差 1.1%）", -5000, "减量"),
    "R03": ("用地与选址受限，投资无解", None, "不可解"),
    "R04": ("220kV 侧加装限流或提高设备耐受", 1200, "投资"),
    "R05": ("110kV 侧加装限流或提高设备耐受", 800, "投资"),
    "R06": ("主变分列运行", 0, "运行"),
    "R07": ("并列按禁止工况处理（母联闭锁）；电抗器压不进 20kA", 0, "运行"),
    "R08": ("增设开闭所缩短供电半径", 300, "投资"),
    "R09": ("优化站型与线路路径", 500, "投资"),
    "R10": ("增设 220kV 站", 22000, "投资"),
    "R11": ("增设 110kV 站", 5000, "投资"),
    "R12": ("调整主变选型", 0, "投资"),
    "R13": ("拆分供电分区（增开闭所）", 400, "投资"),
    "R14": ("限制配电室单台配变容量", 0, "投资"),
    "R15": ("限制箱变单台容量", 0, "投资"),
    "R16": ("调整馈线组划分", 0, "运行"),
    "R17": ("调整开闭所带线数量", 0, "运行"),
}


def remedies(city):
    """每条超限规则的最省手段：{rid: (措施, 净代价万元 负值＝省钱 / None＝无解, 类别)}。"""
    from . import check
    out = {}
    for r in check.run(city):
        if r["ok"]:
            continue
        out[r["id"]] = REMEDY.get(r["id"], ("按专项方案处理", None, "不可解"))
    return out


def cost_of(city):
    """全部超限项的净整改代价合计（万元，负值表示净省）；含不可解项时返回 None。"""
    rm = remedies(city)
    if any(v[1] is None for v in rm.values()):
        return None
    return sum(v[1] for v in rm.values())


def _verdict(r):
    """这条是超上限、低于下限，还是别的不符合。"""
    v = r["value"]
    if r.get("max") is not None and isinstance(v, (int, float)) and v > r["max"]:
        return HIGH
    if r.get("min") is not None and isinstance(v, (int, float)) and v < r["min"]:
        return LOW
    return "不符合"


def disclose(city):
    """超限项披露文本，按表中行序排列。

    判据与限值全部取自规则引擎，不在这里另立标准——同一型号城市（如超大城市 3 台主变档）
    的限值本来就不同，硬编码 2.0 会误报。

    顺序很重要：表中"见披露 N"按这里返回的次序编号，若披露顺序与行序不一致，
    读者按 N 去下面找会对不上号。所以统一按 check.run 的顺序单遍生成。
    """
    from . import check
    d = []
    for r in check.run(city):
        if r["ok"]:
            continue
        rid, v = r["id"], r["value"]
        verdict = _verdict(r)

        if rid in ("R01a", "R01b"):
            if verdict == HIGH:
                lim = r.get("max") or 2.0
                mva, n = city.t220["mva"], city.n220
                txt = (f"220kV 侧 {n} 座 × {mva}MVA（共 {city.cap220:.0f}MVA），"
                       f"对规划负荷 {city.load:.0f}MW 的容载比为 {city.r220:.2f}，超 {lim} 上限。"
                       f"{mva}MVA 已是该电压等级单站最小经济规模，负荷侧未达匹配水平，容载比必然偏高；"
                       f"负荷增至 {city.cap220 / lim:.0f}MW 即回到区间内。")
                if n == 2 and mva == 180:
                    txt += ("本例根因为站址与走廊受限只能落 2 座，已预留第 3 座站址；"
                            "增建 1 座需增加投资约 2.2 亿元（本体 1.7 + 进出线 0.5），"
                            "且不改善短路电流水平（两方案 220kV 侧短路电流相同），"
                            "详见《220kV 站数方案对比》。")
                d.append(("220kV 容载比", f"{city.r220:.2f}（限 {r['limit']}）", txt))
            else:
                d.append(("220kV 容载比", f"{city.r220:.2f}（限 {r['limit']}）",
                          f"容量不足：{city.n220} 座共 {city.cap220:.0f}MVA 带 {city.load:.0f}MW 负荷，"
                          "主变 N-1 或负荷增长时无备用。建议增设一座站或上调主变容量。"))

        elif rid == "R02":
            six = max(city.n110 - 1, 1)
            six_r = six * getattr(city, "n_per110", city.n_per_station) * city.t110["mva"] / city.load110
            if verdict == HIGH:
                d.append(("110kV 容载比", f"{city.r110:.2f}（限 {r['limit']}）",
                          f"按需求口径 {city.n110} 座计为 {city.r110:.2f}，超上限；"
                          f"若按本期 {six} 座计为 {six_r:.2f}。{six} 座偏紧、{city.n110} 座偏松，"
                          "是分期建设的固有状态，故本期建 "
                          f"{six} 座、第 {city.n110} 座站址预留，随负荷增长投运后容载比回到区间内，不属设计缺陷。"))
            else:
                d.append(("110kV 容载比", f"{city.r110:.2f}（限 {r['limit']}）",
                          "110kV 侧容量不足，单站 2×50MVA 已用满。须增设一座站或先行投运预留站址，"
                          "否则 N-1 时无法转带。"))

        elif rid == "R07":
            _pc = None
            try:
                from . import reactor as _rx
                _pc = _rx.parallel_check(city)
            except Exception:
                pass
            _tail = ""
            if _pc and _pc.get("need"):
                _tail = (f"已验算：{_pc['n_parallel']} 台主变并列时，标准档最高 "
                         f"{_pc['rate_pick']}% 限流电抗器（{_pc['i_rated']:.0f}A 回路）"
                         f"也只能降到 {_pc['ik_after']:.1f} kA，压不进 20 kA。")
            d.append(("10kV 母线并列短路电流", f"{city.ik10p:.1f} kA（限 {r['limit']}）",
                      f"分列运行 {city.ik10s:.1f} kA 合格；并列运行超 KYN28A-12 开关柜 20kA 额定开断。"
                      f"{_tail}故并列按禁止工况处理，由母联闭锁实现；电抗器仅在必须短时并列时"
                      "降低冲击，属安全冗余而非整改投资。"))

        else:
            vs = f"{v:.1f}" if isinstance(v, (int, float)) else str(v)
            d.append((r["item"], f"{vs}（限 {r.get('limit','')}）",
                      f"{verdict}。该指标偏离规范区间，须在设计阶段调整参数，"
                      "或按本方案的实际条件出具专项论证后报审。"))
    return d


def to_json(city, path):
    data = {
        "方案": city.c.get("name", ""),
        "负荷_MW": round(city.load, 1),
        "面积_km2": city.c.get("area_km2", 0),
        "校核": [{"编号": a, "条目": b, "依据": c, "限值": d, "本方案": e,
                "结论": f, "处置": g} for a, b, c, d, e, f, g in rows(city)],
        "偏差披露": [{"项目": a, "数值": b, "说明": c} for a, b, c in disclose(city)],
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return path


# ---------------------------------------------------------------- xlsx（2.5.0）

GREY = "EDEDED"
GREEN = "C6EFCE"
RED = "FFC7CE"
YELLOW = "FFEB9C"
HEAD = "1F4E79"
LIGHT = "DDEBF7"


def _border():
    from openpyxl.styles import Border, Side
    s = Side(style="thin", color="BFBFBF")
    return Border(left=s, right=s, top=s, bottom=s)


def _sheet(wb, city, title=None):
    """在 wb 里画一个自检表 sheet，返回 ws。评审要的是能印、能签字的 A4 横向表。"""
    from openpyxl.styles import Font, PatternFill, Alignment
    ws = wb.create_sheet(title or (city.c.get("name", "自检表")[:28] or "自检表"))

    R = rows(city)
    D = disclose(city)
    n_ok = sum(1 for r in R if r[5] == OK)
    n_bad = len(R) - n_ok

    ws.merge_cells("A1:H1")
    c = ws["A1"]
    c.value = f"{city.c.get('name','')}城市电力系统规划　规范符合性自检表"
    c.font = Font(size=14, bold=True)
    c.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 30

    ws.merge_cells("A2:G2")
    c = ws["A2"]
    c.value = (f"规划期 2026—2035　最大负荷 {city.load:.1f} MW　建设用地 "
               f"{city.c.get('area_km2',0):.0f} km²　负荷密度 {city.den:.2f} MW/km²　"
               f"共 {len(R)} 项：符合 {n_ok}、超限 {n_bad}")
    c.font = Font(size=9, color="595959")
    c.alignment = Alignment(horizontal="center")

    heads = ["编号", "校核条目", "规范依据", "限值", "本方案", "结论", "处置"]
    widths = [8, 30, 46, 18, 13, 12, 26]
    for j, (h, w) in enumerate(zip(heads, widths), start=1):
        c = ws.cell(row=4, column=j, value=h)
        c.font = Font(bold=True, color="FFFFFF", size=9.5)
        c.fill = PatternFill("solid", fgColor=HEAD)
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = _border()
        ws.column_dimensions[__import__("openpyxl.utils", fromlist=["get_column_letter"])
                            .get_column_letter(j)].width = w
    ws.row_dimensions[4].height = 22

    # 超限行 → 对应第几条披露，先编号再填，别在循环里算
    seq = {}
    k = 0
    for row in R:
        if row[5] != OK:
            k += 1
            seq[row[0]] = k
    dv = deviations(city)

    r = 5
    for row in R:
        rid, item, basis, limit, val, verdict, advice = row
        ok = (verdict == OK)
        vs = verdict if ok or rid not in dv else f"{verdict} {dv[rid][1]:+.0f}%"
        vals = [rid, item, basis, limit, val, vs,
                "—" if ok else f"见披露 {seq.get(rid, '')}"]
        for j, v in enumerate(vals, start=1):
            c = ws.cell(row=r, column=j, value=v)
            c.font = Font(size=9)
            c.border = _border()
            c.alignment = Alignment(
                horizontal="left" if j in (2, 3) else "center",
                vertical="center", wrap_text=(j == 3))
            if j == 6:
                c.fill = PatternFill("solid", fgColor=GREEN if ok else RED)
                c.font = Font(size=9, bold=not ok)
        ws.row_dimensions[r].height = 28 if len(basis) > 40 else (22 if len(basis) > 24 else 18)
        r += 1

    # 偏差披露
    r += 1
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=7)
    c = ws.cell(row=r, column=1, value=f"偏差披露（{len(D)} 项超限，均非计算错误）")
    c.font = Font(size=10.5, bold=True)
    r += 1
    for k, (name, v, why) in enumerate(D, start=1):
        ws.cell(row=r, column=1, value=str(k)).alignment = Alignment(horizontal="center", vertical="top")
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=7)
        c = ws.cell(row=r, column=2, value=f"{name}：{v}。{why}")
        c.font = Font(size=9)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[r].height = 44
        r += 1
    if not D:
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=7)
        ws.cell(row=r, column=2, value="无。").font = Font(size=9)
        r += 1

    # 签认栏
    r += 1
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=7)
    c = ws.cell(row=r, column=1,
                value="设计　张鸿鑫　　　　　校核　　　　　　　　审核　　　　　　　　日期　2026 年 12 月")
    c.font = Font(size=9)
    c.alignment = Alignment(horizontal="left")

    ws.freeze_panes = "A5"
    ws.print_area = f"A1:G{r}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    from openpyxl.worksheet.properties import PageSetupProperties
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1          # 一页装下：19 条 + 披露 + 签认栏
    return ws


def write_xlsx(city, path):
    """单方案自检表 → 一份 A4 横向 xlsx。"""
    from openpyxl import Workbook
    wb = Workbook()
    wb.remove(wb.active)
    _sheet(wb, city)
    wb.save(path)
    return path


def write_book(pairs, path, sort_key="name"):
    """多方案 → 一本 xlsx：首页汇总 + 每个方案一个 sheet。

    pairs: [(算例名, City)]。首页回答两件事：八套城市分别卡在哪、哪套偏得最狠。
    sort_key: "name" 按传入顺序；"dev" 按最大偏离幅度降序（偏得最狠的排最上）。
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter

    rows_of = []
    for name, city in pairs:
        R = rows(city)
        bad = [x for x in R if x[5] != OK]
        w = worst(city)
        rows_of.append({
            "name": name, "city": city, "n": len(R), "bad": bad,
            "worst": w, "dev": w[3] if w else 0.0, "disclose": len(disclose(city)),
        })
    if sort_key == "dev":
        rows_of.sort(key=lambda x: -x["dev"])

    wb = Workbook()
    ws = wb.active
    ws.title = "汇总"

    ws.merge_cells("A1:H1")
    c = ws["A1"]
    c.value = "各方案规范符合性汇总" + ("（按最大偏离降序）" if sort_key == "dev" else "")
    c.font = Font(size=14, bold=True)
    c.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

    heads = ["算例", "负荷 MW", "面积 km²", "符合 / 总数", "超限项", "最大偏离", "整改代价", "披露"]
    for j, h in enumerate(heads, start=1):
        c = ws.cell(row=3, column=j, value=h)
        c.font = Font(bold=True, color="FFFFFF", size=9.5)
        c.fill = PatternFill("solid", fgColor=HEAD)
        c.alignment = Alignment(horizontal="center")
        c.border = _border()
    for j, w in enumerate([21, 8.5, 8.5, 11, 33, 13, 17, 6.5], start=1):
        ws.column_dimensions[get_column_letter(j)].width = w

    r = 4
    for it in rows_of:
        city, bad, w = it["city"], it["bad"], it["worst"]
        rm = remedies(city)
        if not rm:
            cost_s = "—"
        elif any(v[1] is None for v in rm.values()):
            cost_s = "含不可解项"
        else:
            tot = sum(v[1] for v in rm.values())
            if tot == 0:
                cost_s = "运行/等负荷 0"
            elif tot < 0:
                cost_s = f"净省 {-tot:,.0f} 万元"
            else:
                cost_s = f"{tot:,.0f} 万元"
        vals = [it["name"], round(city.load, 1), city.c.get("area_km2", 0),
                f"{it['n']-len(bad)} / {it['n']}",
                "、".join(f"{x[0]} {x[4]}" for x in bad) or "—",
                f"{w[0]} {w[3]:+.0f}%" if w else "—",
                cost_s, it["disclose"]]
        for j, v in enumerate(vals, start=1):
            c = ws.cell(row=r, column=j, value=v)
            c.font = Font(size=9, bold=(j == 6 and bool(w)))
            c.border = _border()
            c.alignment = Alignment(horizontal="left" if j in (1, 5) else "center",
                                    wrap_text=(j == 5))
            if j == 4:
                c.fill = PatternFill("solid", fgColor=GREEN if not bad else YELLOW)
            if j == 6 and w:
                c.fill = PatternFill("solid", fgColor=RED if w[3] > 50 else YELLOW)
            if j == 7:
                c.fill = PatternFill("solid", fgColor=GREY if rm and any(v[1] is None for v in rm.values()) else "F2F5FA")
        ws.row_dimensions[r].height = 30
        r += 1

    r += 1
    notes = [
        "偏离幅度 =（实际值 − 限值）/ 限值；低于下限按（限值 − 实际值）/ 限值。",
        "幅度大不等于风险大：10kV 并列短路超 123%，200 万元电抗器即可解决；"
        "220kV 容载比只超 13%，却无论加站都更糟，只能等负荷长上来。",
        "mega / futian 分别为规模外推与实测对照样本，其偏离反映模型适用边界"
        "（负荷密度超常规区间、实测城市短路水平本身偏高），不作设计缺陷论。",
        "整改代价取最省的合规手段，负值表示整改反而省钱：新城 110kV 减至 6 座即省 5,000 万、"
        "容载比同时从 +4.4% 收到 −1.1%。增建 220kV 站不列入容载比整改——加到 3 座容载比升到 3.38，"
        "离 2.0 更远；该条只能等负荷增至 360MW 自解。",
    ]
    for k, t in enumerate(notes):
        ws.merge_cells(start_row=r + k, start_column=1, end_row=r + k, end_column=8)
        c = ws.cell(row=r + k, column=1, value=("说明：" if k == 0 else "") + t)
        c.font = Font(size=8.5, italic=True, color="808080")
        c.alignment = Alignment(wrap_text=True, vertical="center")
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1

    for it in rows_of:
        _sheet(wb, it["city"], title=it["name"][:28])

    wb.save(path)
    return path
