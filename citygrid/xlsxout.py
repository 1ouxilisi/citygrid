# -*- coding: utf-8 -*-
"""按 City 计算结果输出投资估算与设备材料清册（xlsx）。"""
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

HEAD = PatternFill("solid", fgColor="1F3864")
SUB = PatternFill("solid", fgColor="D9E2F3")
THIN = Side(style="thin", color="808080")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

SHARES = [("220kV 变电站", 0.1520), ("220kV 线路", 0.1276), ("110kV 变电站", 0.1760),
          ("110kV 线路", 0.0621), ("10kV 电缆线路", 0.1115), ("10kV 架空线路", 0.0404),
          ("10kV 开闭所", 0.0265), ("环网柜", 0.0174), ("配电变压器", 0.0243),
          ("电缆隧道", 0.0497), ("电缆排管", 0.0331), ("配电自动化", 0.0069),
          ("其他费用", 0.1175)]


def _sheet(wb, title, header, rows, widths, note=None):
    ws = wb.create_sheet(title)
    n = len(header)
    for j, h in enumerate(header, 1):
        c = ws.cell(row=1, column=j, value=h)
        c.font = Font(bold=True, color="FFFFFF", size=10)
        c.fill = HEAD
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = BOX
    for i, r in enumerate(rows, 2):
        for j, v in enumerate(r, 1):
            c = ws.cell(row=i, column=j, value=v)
            c.border = BOX
            c.font = Font(size=10)
            c.alignment = Alignment(horizontal="left" if j == 1 else "center",
                                    vertical="center")
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 22
    if note:
        ws.cell(row=len(rows) + 3, column=1, value=note).font = Font(size=9, italic=True, color="808080")
    return ws


def generate(c, path):
    inv = c.inv
    wb = Workbook()
    wb.remove(wb.active)

    # 1 投资估算
    rows, acc = [], 0.0
    fixed = {"220kV 变电站": round(c.st_total, 0)}
    rest = inv - fixed["220kV 变电站"]
    rest_sh = sum(sh for n, sh in SHARES if n not in fixed)
    for name, sh in SHARES:
        amt = fixed[name] if name in fixed else round(rest * sh / rest_sh, 0)
        acc += amt
        rows.append([name, f"{amt/inv*100:.2f}%", f"{amt:,.0f}", f"{amt/c.load:,.0f}"])
    rows.append(["合计", "100.00%", f"{acc:,.0f}", f"{acc/c.load:,.0f}"])
    rows.append(["单位投资", "—", "—", f"{acc*1e4/(c.load*1000):,.0f} 元/kW"])
    _sheet(wb, "投资估算汇总",
           ["项目", "占比", "投资(万元)", "单位投资(万元/MW)"], rows,
           [22, 12, 18, 20],
           note=f"220kV 变电站按校准值 {c.st_cost:,} 万元/座×{c.n220} 座计；其余按同类工程比例分配。")

    # 2 主要设备
    eq = [
        ["220kV 主变压器", f"SSZ11-{c.t220['mva']*1000}/220", "台", c.n220 * c.n_per_station,
         f"{c.t220['mva']}MVA，Uk 高-中 {c.t220['uk_hm']*100:.0f}%"],
        ["110kV 主变压器", f"SZ11-{c.t110['mva']*1000}/110", "台", c.n110 * 2,
         f"{c.t110['mva']}MVA，Uk {c.t110['uk']*100:.1f}%"],
        ["220kV GIS 间隔", "ZF11-252", "间隔", c.n220 * (4 + 2), "含进线、出线、母联、分段"],
        ["110kV GIS 间隔", "ZF11-126", "间隔", c.n110 * (2 + 2), "内桥 + 出线"],
        ["10kV 开关柜", "KYN28-12", "面", c.n10 * 2 + 40, "含进线、馈线、母联、PT"],
        ["并联电容器", "TBB10-6000/334", "组", c.n220 * 4, "6Mvar/组"],
        ["接地变及小电阻", "DKSC-400/10.5", "套", c.n110 * 2, "400kVA，40A"],
        ["环网柜", "SRM-12", "座", round(c.n10 * 2.1), "含负荷开关、熔断器"],
        ["配电变压器", "S13-M-630", "台", c.n10 * 3.8, "公用 + 专用"],
        ["箱式变电站", "YB-12/0.4", "座", round(c.load / 1.2), "12kV/0.4kV"],
    ]
    _sheet(wb, "主要设备材料",
           ["设备名称", "型号规格", "单位", "数量", "备注"],
           [[a, b, d, int(e) if isinstance(e, float) else e, f] for a, b, d, e, f in eq],
           [20, 24, 8, 10, 34])

    # 3 电缆清册
    r10 = c.radius10
    cab = [
        ["220kV 电力电缆", "YJLW03-127/220 1×800", "m",
         round(c.n220 * 13 * 270), "站内引线、主变进线"],
        ["220kV 控制电缆", "KVVP22-0.45/0.75 6×4", "m",
         round(c.n220 * 6 * 1130), "保护、测量、信号"],
        ["110kV 电力电缆", "YJLW03-64/110 1×400", "m",
         round(c.n110 * 9 * 257), "进线、出线"],
        ["10kV 电缆（主干）", "YJV22-8.7/15 3×240", "m",
         round(c.n10 * r10 * 0.6 * 1000), f"供电半径 {r10:.2f}km，电缆化率 60%"],
        ["10kV 电缆（分支）", "YJV22-8.7/15 3×120", "m",
         round(c.n10 * r10 * 0.4 * 1000), "分支线、进户"],
        ["低压电缆", "YJV22-0.6/1 4×120", "m",
         round(c.load * 180), "配变至用户"],
    ]
    tot = sum(r[3] for r in cab)
    cab.append(["合计", "—", "m", tot, f"{tot/1000:.1f} km"])
    _sheet(wb, "电缆清册",
           ["回路类别", "型号规格", "单位", "长度", "说明"], cab,
           [22, 28, 8, 14, 34],
           note="长度含两端预留 1.5m；10kV 按平均供电半径与电缆化率估算。")

    # 4 技术指标
    ind = [
        ["规划面积", f"{c.c['area_km2']} km²", "—"],
        ["最大负荷", f"{c.load:.1f} MW", "—"],
        ["负荷密度", f"{c.den:.2f} MW/km²", "3~15"],
        ["220kV 变电站", f"{c.n220} 座 / {c.cap220:.0f} MVA", "—"],
        ["220kV 容载比", f"{c.r220:.2f}", "2.0~2.3（2 台站型）"],
        ["110kV 变电站", f"{c.n110} 座 / {c.cap110:.0f} MVA", "—"],
        ["110kV 容载比", f"{c.r110:.2f}", "1.8~2.25"],
        ["10kV 出线", f"{c.n10} 回", "—"],
        ["10kV 供电半径", f"{c.radius10:.2f} km", "≤3"],
        ["220kV 短路电流", f"{c.ik220:.1f} kA", "≤40"],
        ["110kV 短路电流", f"{c.ik110:.1f} kA", "≤31.5"],
        ["10kV 短路（分列）", f"{c.ik10s:.1f} kA", "≤40"],
        ["10kV 短路（并列）", f"{c.ik10p:.1f} kA", "≤40（超限须分列）"],
        ["静态投资", f"{c.inv:,.0f} 万元", "—"],
        ["单位投资", f"{c.cost:,} 元/kW", "6000~15000"],
        ["220kV 单站造价", f"{c.st_unit:.1f} 万元/MVA", "36.1~63.0"],
    ]
    _sheet(wb, "技术指标", ["指标", "数值", "限值/参考"], ind, [22, 26, 26],
           note="限值列对应 rules.json 中的校核规则。")

    wb.save(path)
    return path
