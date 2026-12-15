# -*- coding: utf-8 -*-
"""citygrid 命令行入口。"""
import argparse, json, os, sys

from .gen import (City, draw_geo, draw_sld, draw_sld110, draw_sect, draw_room, draw_prot, report)
from . import check as ck
from . import explain as ex
from . import aiguard as guard
from . import spec as osp
from . import probe as opb
from . import ask as oak
from . import job as ojb
from . import reply as orp
from . import xlsxout

TEMPLATE = {
    "name": "某市新城区",
    "area_km2": 60,
    "width_km": 12,
    "height_km": 5,
    "districts": [
        {"name": "西部居住区", "area_km2": 22, "density": 4.8, "type": "res"},
        {"name": "中部商业区", "area_km2": 20, "density": 7.2, "type": "com"},
        {"name": "东部产业区", "area_km2": 18, "density": 7.0, "type": "ind"},
    ],
    "simultaneity": 0.85,
    "system_fault_mva": 8000,
    "line_km_220": 28,
    "transformer_220": {"mva": 180, "uk_hm": 0.14, "uk_hl": 0.24, "n_per": 2},
    "transformer_110": {"mva": 50, "uk": 0.105},
    "unit_cost_yuan_kw": 9073,
    "station_cost_wan": 17000,
}

REQUIRED = ["name", "area_km2", "districts", "simultaneity"]


def validate(cfg):
    errs = []
    for k in REQUIRED:
        if k not in cfg:
            errs.append(f"缺少必填字段：{k}")
    ds = cfg.get("districts") or []
    if not ds:
        errs.append("districts 不能为空")
    s = sum(d.get("area_km2", 0) for d in ds)
    if abs(s - cfg.get("area_km2", s)) > 0.5:
        errs.append(f"分区面积合计 {s:.1f} 与 area_km2 {cfg.get('area_km2')} 不一致")
    for i, d in enumerate(ds):
        if d.get("density", 0) <= 0:
            errs.append(f'districts[{i}] 负荷密度必须为正')
    if not 0 < cfg.get("simultaneity", 0) <= 1:
        errs.append("simultaneity 应在 (0,1] 之间")
    t = cfg.get("transformer_220", {})
    if t.get("n_per", 2) < 1:
        errs.append("transformer_220.n_per 至少为 1")
    # n_per = 1 允许（县域常见），但计算时会置 n1_ok=False 并告警
    return errs


def _load(path):
    cfg = json.load(open(path, encoding="utf-8"))
    errs = validate(cfg)
    if errs:
        print("配置校验失败：", file=sys.stderr)
        for e in errs:
            print("  -", e, file=sys.stderr)
        sys.exit(2)
    return cfg


def _print_issues(issues, quiet=False):
    sm = ck.summary(issues)
    print(f'规则校核：{sm["total"]} 项，通过 {sm["pass"]}，'
          f'不通过 {sm["fail"]}（严重 {sm["error"]} / 告警 {sm["warn"]} / 提示 {sm["info"]}）')
    if not quiet:
        for i in issues:
            mark = "OK " if i["ok"] else "!! "
            v = "" if i["value"] is None else f'{i["value"]:.2f}'
            print(f'  {mark}{i["id"]:5s} {i["item"]:24s} {v:>10s}  限 {i["limit"]:>12s}')
        for i in sm["bad"]:
            print(f'     → {i["advice"]}（依据 {i["basis"]}）')
    return sm


def _cfg(path, scope=None):
    cfg = _load(path)
    if scope:
        cfg["scope"] = scope
    return cfg


def cmd_init(a):
    out = a.output or "citygrid.json"
    if os.path.exists(out) and not a.force:
        print(f"文件已存在：{out}（加 --force 覆盖）", file=sys.stderr)
        sys.exit(1)
    tpl = dict(TEMPLATE)
    if a.scope:
        tpl["scope"] = a.scope
    json.dump(tpl, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"已生成配置模板：{out}")
    print("修改面积、分区密度、主变参数后运行：citygrid build -c", out)


def cmd_check(a):
    c = City(_cfg(a.config, a.scope)).compute()
    print(f'{c.name}（{c.scope}）：负荷 {c.load:.1f}MW，220kV {c.n220} 座，'
          f'110kV {c.n110} 座，10kV {c.n10} 回')
    sm = _print_issues(ck.run(c))
    sys.exit(1 if sm["error"] else 0)


def cmd_explain(a):
    """把校核结果说成人话。数字全部取自结果，不发散、不重算。"""
    c = City(_cfg(a.config, a.scope)).compute()
    issues = ck.run(c)
    sm = ck.summary(issues)
    txt = ex.explain_all(issues, sm)
    # 自审：这段文字如果自己都过不了数字审计，就不该发出去
    guard.assert_clean(txt, guard.whitelist(c, issues, sm), where="说明文本")
    if a.output:
        with open(a.output, "w", encoding="utf-8") as f:
            f.write(txt + "\n")
        print(f"已写出 {a.output}（{len(txt)} 字，数字审计通过）")
    else:
        print(txt)
    sys.exit(1 if sm["error"] else 0)


def cmd_lint_rules(a):
    """校验一份规则集（通常是模型产出的候选）能否进引擎。"""
    try:
        with open(a.path, encoding="utf-8") as f:
            norm = guard.check_rules(json.load(f))
    except guard.RulesRejected as e:
        print(f"拒收：{e}")
        sys.exit(2)
    print(f"通过：{len(norm)} 条规则，编号 " + "、".join(r["id"] for r in norm))


def cmd_spec(a):
    """项目专用阈值：解析覆盖表，实跑对比，列出结论翻转的条目。"""
    with open(a.input, encoding="utf-8") as f:
        text = f.read()
    try:
        ov = osp.parse(text)
    except osp.SpecError as e:
        print("覆盖表有误：%s" % e)
        sys.exit(2)
    print("覆盖 %d 项：" % len(ov))
    for line in osp.describe(ov):
        print("  · " + line)
    c = City(_cfg(a.config, a.scope)).compute()
    flipped = osp.impact(c, ov)
    if not flipped:
        print("\n结论无变化：这些限值改完，本算例的通过/不通过与改前一致。")
    else:
        print("\n结论变化 %d 项：" % len(flipped))
        for f in flipped:
            print("  · %s %s：%s → %s（限值 %s → %s）" % (
                f["id"], f["item"], "通过" if f["before_ok"] else "不通过",
                "通过" if f["after_ok"] else "不通过",
                f["before_limit"], f["after_limit"]))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(ov, f, ensure_ascii=False, indent=2)
        print("\n已写出 %s" % a.json)
    if a.sheet:
        from . import __version__
        txt = osp.sheet(c, ov, project=a.project, note=a.note, version=__version__,
                        lang=getattr(a, "lang", "zh"))
        with open(a.sheet, "w", encoding="utf-8") as f:
            f.write(txt + "\n")
        print("已写出确认单 %s" % a.sheet)


def cmd_probe(a):
    """脏表体检：出列映射报告，低置信度一律待确认。"""
    if not os.path.exists(a.input):
        print("找不到文件：%s" % a.input)
        sys.exit(2)
    en = getattr(a, "lang", "zh") == "en"
    txt = opb.report(a.input, en=en)
    if a.output:
        with open(a.output, "w", encoding="utf-8") as f:
            f.write(txt + "\n")
        print("written to %s" % a.output if en else "已写出 %s" % a.output)
    else:
        print(txt)


def cmd_ask(a):
    """本地检索：只给原文与出处，不给结论。"""
    hits = oak.search(a.query, a.root, top=a.top)
    print(oak.render(a.query, hits))


def cmd_job(a):
    """一件活跑完：文件夹进去，交付目录出来，附交付清单与 QC 自检。"""
    if not os.path.isdir(a.input):
        print("不是文件夹：%s" % a.input)
        sys.exit(2)
    note = ""
    if a.note:
        note = a.note
    r = ojb.run(a.input, a.output, project=a.project, note=note)
    print("交付目录：%s" % os.path.abspath(a.output))
    for fp in r["files"]:
        print("  ✓ %s" % os.path.basename(fp))
    if r["pending"]:
        print("\n待办 %d 项：" % len(r["pending"]))
        for x in r["pending"]:
            print("  · " + x)
    if r["errors"]:
        print("\n未通过 %d 项：" % len(r["errors"]))
        for x in r["errors"]:
            print("  · " + x)
    bad = [q for q in r["qc"] if not q["ok"]]
    print("\nQC 自检：%d 项通过，%d 项不过" % (len(r["qc"]) - len(bad), len(bad)))
    for q in bad:
        print("  · %s %s：%s" % (q["id"], q["name"], "；".join(q["hits"])))
    sys.exit(1 if (r["errors"] or bad) else 0)


def cmd_reply(a):
    """把校核结果写成给客户的邮件草稿；数字全部来自实算，不合规就拒绝输出。"""
    c = City(_cfg(a.config, a.scope)).compute()
    issues = ck.run(c)
    sm = ck.summary(issues)
    try:
        txt = orp.draft(c, issues, sm, lang=a.lang, project=a.project,
                        sender=a.sender, limit=a.limit, tests=a.tests)
    except guard.ForeignNumber as e:
        print("邮件草稿未通过数字审计：%s" % e)
        sys.exit(2)
    if a.output:
        with open(a.output, "w", encoding="utf-8") as f:
            f.write(txt + "\n")
        print("已写出 %s（%d 字，数字审计通过）" % (a.output, len(txt)))
    else:
        print(txt)


def cmd_build(a):
    c = City(_cfg(a.config, a.scope)).compute()
    out = a.output or "output"
    os.makedirs(out, exist_ok=True)
    print(f'{c.name}：负荷 {c.load:.1f}MW  220kV {c.n220} 座容载比 {c.r220:.2f}  '
          f'110kV {c.n110} 座容载比 {c.r110:.2f}  10kV {c.n10} 回')
    print(f'短路：220kV {c.ik220:.1f} / 110kV {c.ik110:.1f} / '
          f'10kV {c.ik10s:.1f}-{c.ik10p:.1f} kA    投资 {c.inv:,.0f} 万元')
    jobs = [("G-01 地理接线", lambda p: draw_geo(c, p), "G-01_地理接线图.pdf"),
            ("G-02 主接线", lambda p: draw_sld(c, p), "G-02_220kV主接线图.pdf"),
            ("G-03 通道断面", lambda p: draw_sect(c, p), "G-03_电缆通道断面图.pdf"),
            ("G-04 配电室平面", lambda p: draw_room(c, p), "G-04_配电室平面图.pdf"),
            ("G-05 保护配置", lambda p: draw_prot(c, p), "G-05_保护配置图.pdf"),
            ("G-06 110kV主接线", lambda p: draw_sld110(c, p), "G-06_110kV主接线图.pdf")]
    for label, fn, name in jobs:
        if not a.no_draw:
            fn(os.path.join(out, name))
            print(f"  ✓ {label}")
    if not a.no_doc:
        report(c, os.path.join(out, "技术指标报告.docx"))
        print("  ✓ 技术指标报告")
    if not a.no_xlsx:
        xlsxout.generate(c, os.path.join(out, "设备材料与投资估算.xlsx"))
        print("  ✓ 设备材料与投资估算")
    _print_issues(ck.run(c), quiet=a.quiet)
    print(f"完成 → {out}")


def cmd_calib(a):
    """用真实规划数据校准生成器"""
    from . import calib
    cases = calib.load_json(a.data)
    if isinstance(cases, dict):
        cases = [cases]
    params = {"n_per": a.n_per, "mw_per_110": a.mw_per_110, "share110": a.share110}
    allrows = []
    for real in cases:
        r = calib.compare(real, **params)
        print(f"\n【{r['name']}】负荷 {r['load_mw']:.0f}MW")
        print(f"  {'项目':<16}{'实际':>10}{'生成':>10}{'偏差':>10}")
        for x in r["rows"]:
            print(f"  {x['label']:<16}{x['real']:>10.2f}{x['gen']:>10.2f}{x['dev']:>+9.1f}%  {x['flag']}")
        for t in calib.diagnose(r):
            print(f"  · {t}")
        allrows.append(r)

    if a.suggest:
        print("\n—— 校准建议 ——")
        for t in allrows:
            d = {x["key"]: x["dev"] for x in t["rows"]}
            if d["n220"] > 10:
                print("  n_per 建议放开至 2~3 台（当前固定 2 台）")
            if d["n110"] > 10:
                print("  mw_per_110 建议由 46 上修至 48~49MW")
    return allrows


def cmd_dist(a):
    """10kV 配网层配置：出线回数、无功补偿、电容电流与接地方式、终端套数。"""
    import json as _json
    from .gen import City
    from .dist import plan
    cfg = _json.load(open(a.config, encoding="utf-8"))
    if a.scope:
        cfg["scope"] = a.scope
    if "districts" in cfg:
        c = City(cfg)
        c.compute()
        mw, area = c.load, cfg.get("area_km2", 0)
    else:
        # 实测对照类配置（只有 load_mw），不经站数模型，直接算配网层
        mw, area = cfg.get("load_mw") or cfg.get("peak_mw"), cfg.get("area_km2", 0)
        if not mw:
            print("配置既无 districts 也无 load_mw，无法计算")
            return
    d = plan(mw, area)
    _a = f'，面积 {area:.0f} km²' if area else ''
    print(f'负荷 {mw:.1f} MW{_a}')
    print(f'10kV 出线 {d["feeder_n"]} 回，每回 {d["feeder_mw"]:.2f} MW')
    print(f'无功补偿 {d["reactive_mvar"]:.0f} MVar（{d["reactive_group"]} 组，'
          f'理论需求 {d["reactive_need_mvar"]:.1f}）')
    print(f'电缆 {d["cable_km"]:.0f} km / 架空 {d["overhead_km"]:.0f} km，'
          f'电容电流 {d["ic_a"]:.1f} A')
    g = d["grounding"]
    print(f'中性点 {g["mode"]}，小电阻 {g["r_ohm"]:.2f} Ω，故障电流 {g["i_fault_a"]:.0f} A')
    print(f'开闭所 {d["open_n"]} 座 / 环网柜 {d["ring_n"]} 座 / 配变 {d["xfmr_n"]} 台')
    t = d["terminals"]
    print(f'终端 DTU {t["dtu"]} + FTU {t["ftu"]} + TTU {t["ttu"]} = {t["total"]} 套')


def cmd_matrix(a):
    """全套算例 × 全部规则的符合性矩阵（xlsx）。2.3.0 新增。"""
    from .matrix import collect, write_xlsx
    cases, rules, mat = collect(a.dir)
    out = a.output or "规则符合性矩阵.xlsx"
    write_xlsx(cases, rules, mat, out)
    ok = [(n, m) for n, e in cases if (m := mat.get(n))]
    print(f"算例 {len(cases)} 个（适用 {len(ok)}），规则 {len(rules)} 条")
    for n, m in ok:
        bad = [v for v in m.values() if not v[0]]
        print(f"  {n:26s} {len(m)-len(bad)}/{len(m)} 通过")
    print("矩阵 ->", out)


def cmd_n1(a):
    """N-1 转带校验：主变失一台、整站失一座，剩余设备带不带得动。2.9.0 新增。"""
    from .gen import City
    from . import n1
    c = City(json.load(open(a.config, encoding="utf-8"))).compute()
    print(f"方案 {c.c.get('name','')}：负荷 {c.load:.1f} MW")
    for r in n1.table(c, n110=a.n110):
        print("  " + " | ".join(r))
    print(n1.summary(c))
    if a.n110:
        print(f"\n对照：110kV 按 {a.n110} 座计")
        for r in n1.table(c, n110=a.n110)[2:]:
            print("  " + " | ".join(r))


def cmd_relcurve(a):
    """可靠性—经济性曲线：九档配置、成本曲线、最优档与盈亏平衡产电比。2.17.0 新增。"""
    from .gen import City
    from . import econcurve as ec
    c = City(json.load(open(a.config, encoding="utf-8"))).compute()
    print(f"方案 {c.c.get('name','')}：负荷 {c.load:.1f} MW，停电损失按产电比 {a.voell:g} 元/kWh"
          f"（--voell 8 为保守口径；分区口径见文末）")
    print(f"{'档位':<14}{'SAIDI':>8}{'投资增量':>12}{'年停电损失':>12}{'20年总成本增量':>16}")
    for r in ec.curve(c, voell=a.voell):
        print(f"{r['name']:<14}{r['saidi']:>6} min{r['d_inv']:>+10,} 万{r['c_out']:>10,.0f} 万"
              f"{r['total']:>+14,.0f} 万")
    b = ec.best(ec.curve(c, voell=a.voell))
    print(f"\n经济最优：{b['name']}（SAIDI {b['saidi']}min，总成本增量 {b['total']:+,.0f} 万）")
    print("各产电比下的最优点：")
    for v in (8, 15, 30, 60, 120):
        bb = ec.best(ec.curve(c, voell=v))
        print(f"  {v:>4} 元/kWh → {bb['name']}（{bb['saidi']}min）")
    rows = ec.curve(c)
    a52 = [r for r in rows if r["saidi"] == 52][0]
    b96 = [r for r in rows if r["saidi"] == 96][0]
    be = ec.breakeven(c, a52, b96)
    print(f"\n盈亏平衡：52min 优于 96min 所需产电比 {be:.1f} 元/kWh")

    z = ec.zonal(c)
    print(f"\n分区产电比（按负荷加权，等效 {z['voell_eq']:.2f} 元/kWh）：")
    for r in z["rows"]:
        print(f"  {r['name']:<10}{r['area_km2']:>5}km²{r['load']:>8.1f}MW"
              f"{r['voell']:>6.0f} 元/kWh → 区内最优 {r['best_name']}（{r['best_saidi']}min）")
    rz = ec.curve(c, voell=z["voell_eq"])
    bz = ec.best(rz)
    bf = ec.best(rz, max_saidi=52)
    print(f"  无约束最优 {bz['name']}（{bz['saidi']}min，{bz['total']:+,.0f} 万）")
    print(f"  合规约束（≥99.99%、≤52min）最优 {bf['name']}（{bf['saidi']}min，"
          f"投资增量 {bf['d_inv']:+,.0f} 万、20 年停电损失现值 {bf['pv_out']:,.0f} 万）")


def cmd_phasing(a):
    """分期建设的资金时间价值：同一笔钱按实际节奏投放，现值差多少。2.19.0 新增。"""
    from .gen import City
    from . import phasing
    c = City(json.load(open(a.config, encoding="utf-8"))).compute()
    r = phasing.compare(c, rate=a.rate)
    sch = r["schedule"]
    print(f"方案 {c.c.get('name','')}：折现率 {sch['rate']*100:.1f}%，基准年 {sch['base_year']}")
    print(f"{'年份':<8}{'当年投资':>12}{'折现系数':>10}{'现值':>12}{'累计现值':>12}")
    for x in sch["rows"]:
        print(f"{x['year']:<8}{x['inv']:>10,} 万{x['disc']:>10.4f}{x['pv']:>10,.0f} 万{x['cum_pv']:>10,.0f} 万")
    print(f"{'合计':<8}{sch['total']:>10,} 万{'':>10}{sch['pv']:>10,.0f} 万")
    L, F = r["lump"], r["phased"]
    print(f"\n一次投：投资现值 {L['inv']:,.0f} 万　LCC {L['lcc']:,.0f} 万　度电 {L['unit_cost']:.4f} 元/kWh")
    print(f"分期投：投资现值 {F['inv']:,.0f} 万　LCC {F['lcc']:,.0f} 万　度电 {F['unit_cost']:.4f} 元/kWh")
    print(f"差额　：投资 {r['d_inv']:,.0f} 万　LCC {r['d_lcc']:,.0f} 万（-{r['d_ratio']*100:.1f}%）"
          f"　度电 {r['d_unit']:.4f} 元/kWh")
    print(f"每 1 亿元推迟一年，现值省 {phasing.defer_value(10000):.0f} 万元")


def cmd_tariff(a):
    """损耗电价的分时修正：损耗往峰里堆，平均电价买不到它。2.21.0 新增。"""
    from .gen import City
    from . import tariff
    c = City(json.load(open(a.config, encoding="utf-8"))).compute()
    print(f"方案 {c.c.get('name','')}：平价 {a.flat:.2f} 元/kWh，峰谷比 {a.ratio:.1f}:1")
    pr = tariff.prices(a.flat, a.ratio)
    print(f"峰 {pr['peak']:.3f} / 平 {pr['flat']:.3f} / 谷 {pr['valley']:.3f}，"
          f"负荷形状 峰{tariff.SHAPE['peak']:.2f}/平{tariff.SHAPE['flat']:.2f}/谷{tariff.SHAPE['valley']:.2f}")
    print(tariff.summary(c, flat=a.flat, ratio=a.ratio))
    print("\n峰谷价差扫描：")
    for x in tariff.compare(c, flat=a.flat)["rows"]:
        print(f"  {x['ratio']:.1f}:1 → 损耗电价 {x['loss_price']:.3f}，"
              f"LCC {x['lcc']:,.0f} 万，度电 {x['unit_cost']:.4f} 元/kWh")


def cmd_zrel(a):
    """分区可靠性：全城一个 SAIDI 是不是浪费，分区定档算不算得过来。2.28.0 新增。"""
    from .gen import City
    from . import zrel
    c = City(json.load(open(a.config, encoding="utf-8"))).compute()
    print(f"方案 {c.c.get('name','')}")
    print(zrel.summary(c))
    e = zrel.equal(c, 52.0)
    print(f"\n等效守恒枚举：{e['feasible']} 个可行组合，最优等效 {e['saidi_eq']:.1f}min，"
          f"合计 {e['total']:,.0f} 万，比统一 52 省 {e['save']:,.0f} 万")
    print("\n边际成本：")
    for m in zrel.marginal():
        arrow = "升" if m["up"] else "降"
        print(f"  {m['from']} → {m['to']}（{arrow} {abs(m['d_saidi'])}min）"
              f"　{m['d_inv']:+,.0f} 万　{m['per_min']:.0f} 万/min")
    k = zrel.ceiling(c)
    print(f"\n提档天花板：全场损失现值 {k['base_out']:,.0f} 万，加权产电比 {k['voell']:.1f} 元/kWh")
    for r in k["rows"]:
        print(f"  {r['name']}（{r['saidi']}min）投资 {r['inv']:,.0f} 万、省损失 {r['save_out']:,.0f} 万，"
              f"比值 {r['ratio']:.2f}{'（投资已超全场损失，任何产电比都不划算）' if r['impossible'] else ''}")


def cmd_gates(a):
    """改一座站要过八道关。2.36.0 新增。"""
    from .gen import City
    from . import gates as G
    c = City(json.load(open(a.config, encoding="utf-8"))).compute()
    s = G.summary(c)
    print(f"方案 {c.c.get('name','')}　变更：{G.run(c)['change']}\n")
    print(f"{'关':>2}  {'环节':<12}{'判据':<16}{'改前':>11}{'改后':>11}  {'动作':<14}{'结论'}")
    for r in s["rows"]:
        print(f"{r['k']:>2}  {r['name']:<12}{r['rule']:<16}{r['before']:>11}{r['after']:>11}  "
              f"{r['act']:<14}{'过' if r['ok1'] else '不过'}")
    print(f"\n{s['verdict']}")


def cmd_split35(a):
    """35kV 层能不能补容载比。2.40.0 新增。"""
    from .gen import City
    from . import split35 as S
    c = City(json.load(open(a.config, encoding="utf-8"))).compute()
    d = S.summary(c)
    s = d["split"]
    print(f"方案 {c.c.get('name','')}　负荷 {c.load:.0f}MW　110kV 承荷 "
          f"{getattr(c,'load110',c.load):.0f}MW")
    print(f"\n固定 {s['total']} 座：r=1.9 需 {s['need']:,.0f}MVA，全按 110kV 最多 "
          f"{max(r['cap'] for r in s['rows']):,.0f}MVA")
    print(f"\n{'路径':<16}{'增量':>9}{'代价（万）':>16}{'站址':>6}")
    r = d["routes"]
    print(f"{'升主变至 3×63':<16}{r['up']['cap']:>8.0f}M{r['up']['cost_low']:>8,.0f}~{r['up']['cost_high']:,.0f}{'0':>6}")
    print(f"{'加 110kV 站':<16}{r['add110']['cap']:>8.0f}M{r['add110']['cost']:>16,.0f}{r['add110']['site']:>6}")
    print(f"{'加 35kV 站':<16}{r['add35']['cap']:>8.0f}M{r['add35']['cost']:>16,.0f}{r['add35']['site']:>6}")
    print(f"\n{d['verdict']}")
    print(f"升主变比加 110kV 省 {r['save_vs_110']:,.0f} 万，比加 35kV 省 {r['save_vs_35']:,.0f} 万")


def cmd_shcompare(a):
    """两个算例并排跑：通用性实测。2.38.0 新增。"""
    from .gen import City
    from . import shcompare as S
    ca = City(json.load(open(a.config, encoding="utf-8"))).compute()
    cb = City(json.load(open(a.ref, encoding="utf-8"))).compute()
    c = S.compare(ca, cb)
    print(f"基准 {ca.c.get('name','')}　对照 {cb.c.get('name','')}")
    print(f"\n{'指标':<16}{'基准':>12}{'对照':>14}{'倍数':>9}")
    for r in c["rows"]:
        fmt = "{:,.2f}" if (r["shanghai"] or 0) < 1000 else "{:,.0f}"
        print(f"{r['name']:<16}{fmt.format(r['newtown']):>12}{fmt.format(r['shanghai']):>14}"
              f"{('×%.2f' % r['ratio']) if r['ratio'] else '—':>9}")
    v = S.verdict(c)
    print(f"\n负荷比 {v['load_x']:.1f} 倍；容载比 {v['r_diff'][0]:.3f} / {v['r_diff'][1]:.3f}；"
          f"升档代价 {v['cost_x']:.1f} 倍")
    print(f"追加投入倍数 基准 {v['ratio_lo'][0]:.2f}~{v['ratio_hi'][0]:.2f}　"
          f"对照 {v['ratio_lo'][1]:.2f}~{v['ratio_hi'][1]:.2f}　"
          f"全部不划算：{'是' if v['all_over'][0] and v['all_over'][1] else '否'}")


def cmd_landing(a):
    """混配站型的落地校核：短路这一关。2.35.0 新增。"""
    from .gen import City
    from . import landing as L
    c = City(json.load(open(a.config, encoding="utf-8"))).compute()
    s = L.summary(c)
    u = s["up"]
    print(f"方案 {c.c.get('name','')}　负荷 {c.load:.2f}MW")
    print(f"\n升档后容载比 {s['r']:.3f}（合规），主变代价 {s['trafo_low']:,.0f}~{s['trafo_high']:,.0f} 万")
    print(f"10kV 侧单台短路 {u['before']:.2f} kA（{u['cab_before']:.1f}kA 柜）"
          f" → {u['after']:.2f} kA（需 {u['cab_after']:.1f}kA 柜），涨 {u['rise_pct']:.1f}%")
    print(f"该站 {u['cells']} 面 10kV 柜提级，+{u['extra']:,.0f} 万")
    print(f"\n总结算 {s['total_low']:,.0f}~{s['total_high']:,.0f} 万；比第 7 座省 {s['save_vs_7']:,.0f} 万")
    print(f"超 25kA 柜：{'是' if u['over25'] else '否'}　220kV 那处 r={s['r220']:.2f} 仍无解")


def cmd_mixst(a):
    """容载比的解：错配一座站。2.34.0 新增。"""
    from .gen import City
    from . import mixst as M
    c = City(json.load(open(a.config, encoding="utf-8"))).compute()
    s = M.summary(c)
    b = s["best"]
    print(f"方案 {c.c.get('name','')}　负荷 {c.load:.2f}MW")
    print(f"110kV 合规总容量需 {s['need'][0]:.1f}~{s['need'][1]:.1f} MVA（r 1.9~2.1）")
    print(f"\n{'路径':<22}{'容量':>8}{'r':>8}  {'合规':<6}{'增量':>8}")
    for o in s["options"]:
        print(f"{o['name']:<22}{o['tot']:>8,.0f}{o['r']:>8.3f}  "
              f"{'是' if o['ok'] else '否':<6}{'—' if o['note']=='现状' else o['note']}")
    print(f"\n最小增量：{b['k']} 座升 {b['up']:.0f}MVA，总 {b['tot']:.0f}MVA，r={b['r']:.3f}")
    print(f"代价 {b['cost_low']:,.0f}~{b['cost_high']:,.0f} 万（只换主变 {b['gain']:.0f}MVA）")
    print(f"比第 7 座省 {s['save_vs_7']:,.0f} 万；220kV 那处 r={s['r220']:.2f} 仍无解")


def cmd_peer(a):
    """横向位置：负荷密度与单站供荷的分位对比。2.33.0 新增。"""
    from .gen import City
    from . import peer as PR
    c = City(json.load(open(a.config, encoding="utf-8"))).compute()
    s = PR.summary(c)
    cv = s["city"]
    print(f"方案 {c.c.get('name','')}　负荷 {cv['load']:.2f}MW　110kV {cv['n110']} 座")
    print(f"\n负荷密度 {cv['den']:.2f} MW/km²　建成区样本 {s['n_den']} 个，"
          f"区间 {s['den_min']:.2f}~{s['den_max']:.2f}，分位 {s['den_pct']*100:.0f}%")
    for r in s["urban"]:
        print(f"  {r['name']:<16}{r['den']:>8.2f}")
    print(f"\n单站供荷 {cv['per']:.1f} MW/座　样本 {s['n_per']} 个，"
          f"区间 {s['per_min']:.1f}~{s['per_max']:.1f}，分位 {s['per_pct']*100:.0f}%")
    for r in s["per"]:
        print(f"  {r['name']:<16}{r['per']:>8.1f}")
    sl = PR.slot(c)
    print(f"\n{n_slot(c)} 座合规所需单站容量 {sl['need'][0]:.1f}~{sl['need'][1]:.1f} MVA；"
          f"标准站型 {sl['std'][0]:.0f}/{sl['std'][1]:.0f}/{sl['std'][2]:.0f}，"
          f"落在区间内的：{sl['fit'] or '无'}")


def n_slot(c):
    return c.c.get("n110") or c.n110


def cmd_veto(a):
    """不该花的钱：六笔追加投入的统一结算。2.32.0 新增。"""
    from .gen import City
    from . import veto as V
    c = City(json.load(open(a.config, encoding="utf-8"))).compute()
    print(f"方案 {c.c.get('name','')}")
    it = V.items(c)
    st = V.stats(c)
    print(f"\n全场停电损失现值 {it['base_out']:,.0f} 万，加权产电比 {it['voell']:.1f} 元/kWh\n")
    print(f"{'项目':<16}{'投入':>10}{'可省':>10}{'倍数':>7}  {'规模否决':<8}{'需产电比':>9}")
    for r in it["rows"]:
        print(f"{r['name']:<16}{r['inv']:>10,.0f}{r['ben']:>10,.0f}{r['ratio']:>7.2f}  "
              f"{'是' if r['over'] else '否':<8}{r['voell_need']:>9.0f}")
    print(f"\n合计投入 {st['inv_sum']:,.0f} 万，合计可省 {st['ben_sum']:,.0f} 万，"
          f"整体 {st['inv_sum']/st['ben_sum']:.2f} 倍")
    print(f"倍数区间 {st['min']:.2f}~{st['max']:.2f}，平均 {st['mean']:.2f}；"
          f"全部大于 4 倍：{'是' if st['all_over_4'] else '否'}")
    print(f"规模否决（投入 > 全场损失总额）{st['over_total']} / {it['n']} 条")
    print(f"要翻本，加权产电比至少得从 {it['voell']:.0f} 涨到 "
          f"{min(r['voell_need'] for r in it['rows']):.0f} 元/kWh")


def cmd_siting(a):
    """站址：2 座 220kV 是不是几何唯一解。2.31.0 新增。"""
    from .gen import City
    from . import siting as S
    c = City(json.load(open(a.config, encoding="utf-8"))).compute()
    print(f"方案 {c.c.get('name','')}")
    h = a.height
    cov = S.coverage(c, h=h)
    print(f"\n规划区 {cov['W']:.0f}×{cov['H']:.0f} km，两座 220kV 间距 {cov['gap']:.2f} km")
    print(f"区内任一点到最近站的最大距离 {cov['max_min_dist']:.2f} km")
    print(f"满足 {S.R_MIN:.0f}km 站距的点：{cov['n']} / {cov['total']}"
          f"（{cov['area_km2']:.2f} km²）")
    print("\n站距要求放宽的代价：")
    for r in S.tradeoff(c, h=h):
        g = r["gain"]
        print(f"  ≥{r['r_min']:.1f}km：可选 {r['area_km2']:5.2f} km²（{r['n']:4d} 点）"
              f"　供电距离改善 {'无' if g is None or g < 0.01 else f'{g*100:.1f}%'}")
    s = S.summary(c, h=h)
    if s["eff"]:
        e = s["eff"]
        print(f"\n要真改善得放宽到 {e['r_min']:.1f}km：改善 {e['gain']*100:.1f}%，"
              f"年省线损 {e['year']:.0f} 万，现值 {e['pv']:,.0f} 万，"
              f"对 {e['inv']:,.0f} 万投资是 {e['ratio']:.2f} 倍")


def cmd_forecast(a):
    """负荷预测区间与容载比窗口。2.30.0 新增。"""
    from .gen import City
    from . import forecast as F
    c = City(json.load(open(a.config, encoding="utf-8"))).compute()
    print(f"方案 {c.c.get('name','')}")
    pop = a.pop or c.c.get("population_wan", 30.0)
    b = F.bands(c, pop_wan=pop)
    print(f"\n四路算法（人口 {b['pop_wan']:.0f} 万，Tmax {b['tmax']:,.0f} h）：")
    for r in b["rows"]:
        print(f"  {r['name']}：{r['mw']:7.1f} MW　{r['note']}")
    print(f"  区间 {b['min']:.1f} ~ {b['max']:.1f} MW，基准 {b['base']:.1f} MW")
    w = F.window(c)
    print(f"\n220kV 合规窗口 {w['r220'][0]:.0f} ~ {w['r220'][1]:.0f} MW，"
          f"本期 {w['load']:.1f} MW {'合规' if w['ok220'] else '超上限'}")
    print("110kV 各站数的合规窗口：")
    for r in w["rows"]:
        mark = "　← 本期落点" if r["lo"] <= w["load"] <= r["hi"] else ""
        print(f"  {r['n']} 座（{r['cap']:.0f} MVA）：{r['lo']:6.1f} ~ {r['hi']:6.1f} MW{mark}")
    print("死区（任何站数都不合规）：" + "、".join(
        f"{g['from']:.1f}~{g['to']:.1f}" for g in w["gaps"]))
    for hit in w["hit"]:
        print(f"本期 {w['load']:.1f} MW 落在死区 {hit['from']:.1f}~{hit['to']:.1f}（宽 {hit['width']:.1f} MW）")
    print("\n负荷变化的影响：")
    for r in F.station_effect(c):
        print(f"  {r['load']:6.1f} MW（×{r['scale']:.2f}）r220={r['r220']:.2f} "
              f"n110={r['n110']} r110={r['r110']:.2f}　投资{r['d_inv']:+9,.0f} 万　度电 {r['unit']:.4f}")


def cmd_duration(a):
    """停电时长分布：SAIDI 之外的那一维。2.29.0 新增。"""
    from .gen import City
    from . import duration as d
    c = City(json.load(open(a.config, encoding="utf-8"))).compute()
    print(f"方案 {c.c.get('name','')}")
    s = d.summary(c)
    print(f"数据中心切出 {s['rows'][0]['kinds']['dc']['load']:.1f} MW\n")
    print("四套分布（年 SAIDI 全为 52min）：")
    for r in s["rows"]:
        print(f"  {r['name']}：{r['n_year']:.1f} 次/年，年损失 {r['c_year']:,.1f} 万，"
              f"现值 {r['pv']:,.0f} 万，为最低者的 {r['ratio']:.2f} 倍")
        for k, v in r["kinds"].items():
            print(f"     {d.KIND_NAME.get(k,k)} {v['load']:6.1f}MW"
                  f"　等效 {v['hours']:.3f}h　{v['c_year']:8.1f} 万")
    print(f"\n最贵/最省 = {s['spread']:.2f} 倍（同一个 SAIDI）")
    print(f"数据中心最贵/最省 = {s['dc_spread']:.1f} 倍")
    for t in (60, 240):
        print(f"单次 ≥{t}min 的年次数：" + "　".join(
            f"{n} {d.tail(pf, t):.2f}" for n, pf in d.PROFILES))


def cmd_backtest(a):
    """超支口径的辨析：决算/概算、概算/估算、结算/合同三套分布。2.27.0 新增。"""
    from .gen import City
    from . import backtest
    c = City(json.load(open(a.config, encoding="utf-8"))).compute()
    print(f"方案 {c.c.get('name','')}")
    print(backtest.summary(c))
    for k, b in backtest.BASES.items():
        print(f"\n[{k}] {b['name']}　样本 {b['n']}　{b['note']}")
        print(f"      来源：{b['src']}")


def cmd_zoning(a):
    """分区投资分摊与分区时序：能切的只有配网，站不可切。2.25.0 新增。"""
    from .gen import City
    from . import zoning
    c = City(json.load(open(a.config, encoding="utf-8"))).compute()
    print(f"方案 {c.c.get('name','')}")
    print(zoning.summary(c, rate=a.rate))
    sp = zoning.split(c)
    print(f"\n三层拆分：站本体 {sp['station']:,.0f} 万　220kV 进出线 {sp['line220']:,.0f} 万　"
          f"线网与配网 {sp['network']:,.0f} 万")


def cmd_selfcheck(a):
    """本方案 × 全部规则的自检表（报审附件）。2.4.0 新增 json，2.5.0 加 xlsx 与批量。"""
    import glob as _glob
    from .gen import City
    from .checklist import rows, disclose, to_json, write_xlsx, write_book, OK

    if a.dir:                                        # 批量：一本汇总 + 每方案一页
        pairs, skipped = [], []
        for f in sorted(_glob.glob(os.path.join(a.dir, "*.json"))):
            name = os.path.splitext(os.path.basename(f))[0]
            try:
                pairs.append((name, City(json.load(open(f, encoding="utf-8"))).compute()))
            except Exception as e:                   # 实测对照类（只有 load_mw）
                skipped.append((name, str(e)[:40]))
        out = a.output or "自检表汇总.xlsx"
        write_book(pairs, out, sort_key=a.sort)
        print(f"算例 {len(pairs) + len(skipped)} 个（可出表 {len(pairs)}），跳过 {len(skipped)}")
        for n, e in skipped:
            print(f"  {n:26s} 不适用：{e}")
        from .checklist import worst as _worst
        if a.sort == "dev":
            pairs.sort(key=lambda p: -(_worst(p[1])[3] if _worst(p[1]) else 0))
        for n, c in pairs:
            R = rows(c)
            bad = [x for x in R if x[5] != OK]
            w = _worst(c)
            wd = f"　最大偏离 {w[0]} {w[3]:+.0f}%" if w else ""
            print(f"  {n:26s} {len(R)-len(bad)}/{len(R)} 通过　"
                  f"超限 {'、'.join(x[0] for x in bad) or '—'}{wd}")
        print("汇总 ->", out)
        return

    if not a.config:
        print("需要 -c 单个方案，或 -d 算例目录", file=sys.stderr)
        raise SystemExit(2)

    c = City(json.load(open(a.config, encoding="utf-8"))).compute()
    R = rows(c)
    bad = [r for r in R if r[5] != OK]
    print(f"方案 {c.c.get('name','')}：{len(R)} 条 / 符合 {len(R)-len(bad)} / 超限 {len(bad)}")
    for rid, item, _b, limit, val, verdict, _ad in bad:
        print(f"  {rid:5s} {item[:24]:26s} 限 {limit:14s} 本方案 {val:10s} {verdict}")
    D = disclose(c)
    print(f"偏差披露 {len(D)} 条")
    if a.output:
        if a.output.lower().endswith(".xlsx"):
            write_xlsx(c, a.output)
        else:
            to_json(c, a.output)
        print("自检表 ->", a.output)


def cmd_shortfall(a):
    """未达标说明：差多少 / 补什么 / 代价在哪一级。客户看的是一页决策，不是 20 行表。"""
    from .gen import City
    from . import shortfall as osf
    c = City(json.load(open(a.config, encoding="utf-8"))).compute()
    txt = osf.report(c, project=a.project or "", lang=a.lang)
    if a.output:
        with open(a.output, "w", encoding="utf-8") as f:
            f.write(txt)
        print("written to %s" % a.output if a.lang == "en" else "已写出 %s" % a.output)
        return
    print(txt)


def cmd_watch(a):
    """规则一变，谁的结论失效。订阅能不能收年费，取决于这条命令跑不跑得通。2.53.0。

    没有 --state 时只算指纹、不落盘；给了就做一次对比并更新。
    指纹没变时不做第二次校核——重算一遍再报「没变」，是把算力当诚意。
    """
    from .gen import City
    from . import watch as ow
    from . import __version__

    cfg = json.load(open(a.config, encoding="utf-8"))
    city = City(cfg).compute()
    params = {k: v for k, v in cfg.items()
              if k in ("area_km2", "peak_mw", "load_mw", "n220", "n110", "n35",
                       "cap220_mva", "cap110_mva", "cap35_mva", "simultaneity",
                       "system_fault_mva", "districts")}
    fp = ow.fingerprint(params, version=__version__)
    state = ow.load_state(a.state) if a.state else None
    items = {r["id"]: r["item"] for r in ck.load_rules()}

    if a.state and state and state.get("fingerprint") == fp:
        print(ow.report(fp, state.get("fingerprint"), {k: [] for k in
                                                      ("worse", "better", "moved",
                                                       "added", "removed")},
                        lang=a.lang, project=a.project or cfg.get("name", ""), items=items))
        return

    results = ck.run(city)
    snap = ow.snapshot(results)
    if a.state and state:
        d = ow.diff(state.get("snapshot", {}), snap)
        txt = ow.report(fp, state.get("fingerprint"), d, lang=a.lang,
                        project=a.project or cfg.get("name", ""), items=items,
                        n_items=len(snap))
        if a.output:
            with open(a.output, "w", encoding="utf-8") as f:
                f.write(txt)
            print("written to %s" % a.output if a.lang == "en" else "已写出 %s" % a.output)
        else:
            print(txt)
        ow.save_state(a.state, fp, snap)
        return

    txt = ow.report(fp, None, {k: [] for k in ("worse", "better", "moved", "added", "removed")},
                    lang=a.lang, project=a.project or cfg.get("name", ""), items=items)
    if a.output:
        with open(a.output, "w", encoding="utf-8") as f:
            f.write(txt)
        print("written to %s" % a.output if a.lang == "en" else "已写出 %s" % a.output)
    else:
        print(txt)
    if a.state:
        ow.save_state(a.state, fp, snap)


def cmd_baseline(a):
    """合规基线：公开数据能判的几条，跑真实城市样本。2.52.0 新增。

    不给 -c 就跑内置样本库；给 -c 就把这个城市插进去一起判。
    和 shortfall 的分工：shortfall 讲「你这一个方案差在哪」，
    baseline 讲「这个行业里公开数据能证明什么、证不到什么」。
    """
    from . import compliance_baseline as cbl
    rows = cbl.load(a.samples) if a.samples else None
    if a.config:
        cfg = json.load(open(a.config, encoding="utf-8"))
        mine = {"name": a.project or cfg.get("name", "本方案"),
                "scope": cfg.get("scope", "市辖区"),
                "area_km2": cfg.get("area_km2"),
                "peak_mw": cfg.get("peak_mw") or cfg.get("load_mw"),
                "n220": cfg.get("n220"), "cap220_mva": cfg.get("cap220_mva"),
                "n110": cfg.get("n110"), "cap110_mva": cfg.get("cap110_mva"),
                "source": "本方案输入"}
        rows = list(rows or cbl.load()) + [mine]
    txt = cbl.report(rows, project=a.project or "", lang=a.lang)
    if a.output:
        with open(a.output, "w", encoding="utf-8") as f:
            f.write(txt)
        print("written to %s" % a.output if a.lang == "en" else "已写出 %s" % a.output)
        return
    print(txt)


def cmd_sc(a):
    """IEC 60909 短路电流（等效电压源法）。输入可以是 xlsx 或 json。2.46.0 新增。"""
    from .iec60909 import solve, read_excel, load_network, write_excel, write_template

    if a.template:
        base = load_network(a.input) if a.input else None
        write_template(a.template, base)
        print("输入模板 ->", a.template)
        print("在 Fault / Sources / Transformers / Cables 四个表里填数，再跑：")
        print(f"  citygrid sc -i {a.template} -o result.xlsx")
        return

    if not a.input:
        print("需要 -i 指定输入（xlsx 或 json），或用 --template 先导一张空白表")
        return
    try:
        net = read_excel(a.input) if a.input.lower().endswith((".xlsx", ".xlsm")) \
            else load_network(a.input)
    except ValueError as e:                 # 客户表不合规：把整张问题清单一次说完
        lines = [ln for ln in str(e).splitlines() if ln.startswith("  - ")]
        print("输入表被退回，%d 处要改：" % len(lines))
        for ln in lines:
            print(ln)
        sys.exit(2)
    r = solve(net)

    z = r["z_ohm"]
    print(f'IEC 60909-0 短路电流　Un = {r["un_kv"]:g} kV　c = {r["c_max"]:g}')
    print(f'Zk   = {z.real:.5f} + j{z.imag:.5f} Ω　|Zk| = {abs(z):.5f} Ω')
    print(f'R/X  = {r["r_over_x"]:.3f}')
    print(f"Ik'' = {r['ik_ka']:.2f} kA")
    print(f'ip   = {r["ip_ka"]:.1f} kA　(κ = {r["kappa"]:.3f})')
    if a.output:
        write_excel(r, a.output)
        print("结果 ->", a.output)


def cmd_compare(a):
    """两套参数同负荷对比：站数 / 容载比 / 短路 / 投资。2.2.0 新增。"""
    import json as _json
    from .gen import City
    from .compare import diff, summary
    ca = City(_json.load(open(a.config, encoding="utf-8"))).compute()
    cb = City(_json.load(open(a.other, encoding="utf-8"))).compute()
    rows = diff(ca, cb, line_cost=a.line_cost)
    print(f'{"指标":<14}{"A 方案":>12}{"B 方案":>12}   判定')
    print("-" * 62)
    for r in rows:
        print(f'{r["name"]:<14}{r["a"]:>12}{r["b"]:>12}   {r["judge"]}')
    print("-" * 62)
    for s in summary(rows):
        print("·", s)


def cmd_gridfig(a):
    """只出 10kV 配电网网格划分图（A1 单页）。2.0.0 新增。"""
    import json as _json
    from .gen import City
    cfg = _json.load(open(a.config, encoding="utf-8"))
    if a.scope:
        cfg["scope"] = a.scope
    if "districts" not in cfg:
        print("该配置只有总负荷、没有分区（districts），定不出站址与网格，无法出网格图。")
        print("网格图需要含 districts 的规划配置；实测对照类请用 `citygrid dist` 只算配网参数。")
        return
    c = City(cfg).compute()
    out = a.output or "C-11_10kV配电网网格划分图.pdf"
    c.dist_figure(out)
    from .distfig import plan_grid
    g, cols, rows = plan_grid(c)
    cnt = {}
    for r in g:
        cnt[r[1]] = cnt.get(r[1], 0) + 1
    print(f'{cols}×{rows} 共 {len(g)} 格：A {cnt.get("A",0)} / B {cnt.get("B",0)} / C {cnt.get("C",0)}')
    print(f'出线 {sum(r[3] for r in g)} 回、开闭所 {sum(r[4] for r in g)} 座')
    print("图纸 ->", out)


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="citygrid", description="城市电网方案参数化生成器：一组参数，七份成果")
    from . import __version__
    ap.add_argument("-v", "--version", action="version", version=f"citygrid {__version__}")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("init", help="生成配置模板")
    p.add_argument("-o", "--output")
    p.add_argument("-f", "--force", action="store_true")
    p.add_argument("--scope", default=None,
                   choices=["urban", "county", "metro"],
                   help="统计口径：urban 城区/新区（默认）、county 县域、metro 中心城区")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("check", help="只做规则校核，不出图")
    p.add_argument("-c", "--config", required=True)
    p.add_argument("--scope", default=None,
                   choices=["urban", "county", "metro"],
                   help="覆盖配置中的口径（不改文件）")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("explain", help="校核结果转人话（三段式，数字可审计）")
    p.add_argument("-c", "--config", required=True)
    p.add_argument("--scope", default=None,
                   choices=["urban", "county", "metro"])
    p.add_argument("-o", "--output", default=None, help="写出 md 文件，缺省打印")
    p.set_defaults(fn=cmd_explain)

    p = sub.add_parser("lint-rules", help="校验规则集 schema（AI 产物的准入门）")
    p.add_argument("-i", "--input", dest="path", required=True)
    p.set_defaults(fn=cmd_lint_rules)

    p = sub.add_parser("reply", help="给客户的邮件草稿（中/英，数字可审计）")
    p.add_argument("-c", "--config", required=True)
    p.add_argument("--scope", default=None, choices=["urban", "county", "metro"])
    p.add_argument("--lang", default="en", choices=["en", "zh"])
    p.add_argument("--project", default="")
    p.add_argument("--sender", default="")
    p.add_argument("--limit", type=int, default=3, help="展开几条待处理项")
    p.add_argument("--tests", type=int, default=None, help="实际测试数，给了才写进信里")
    p.add_argument("-o", "--output", default=None)
    p.set_defaults(fn=cmd_reply)

    p = sub.add_parser("job", help="一件活跑完：体检→确认单→说明→交付清单")
    p.add_argument("-i", "--input", required=True, help="客户文件夹")
    p.add_argument("-o", "--output", default="./delivery")
    p.add_argument("--project", default="")
    p.add_argument("--note", default="", help="写进确认单的补充说明")
    p.set_defaults(fn=cmd_job)

    p = sub.add_parser("spec", help="项目专用阈值：覆盖限值并实测结论变化")
    p.add_argument("-i", "--input", required=True, help="覆盖表（符号 = 数值）")
    p.add_argument("-c", "--config", required=True)
    p.add_argument("--scope", default=None, choices=["urban", "county", "metro"])
    p.add_argument("--json", default=None, help="把覆盖字典写成 json")
    p.add_argument("--sheet", default=None, help="出具《项目阈值确认单》md（带签字栏）")
    p.add_argument("--project", default="", help="确认单上的项目名")
    p.add_argument("--note", default="", help="确认单上的补充说明")
    p.add_argument("--lang", default="zh", choices=["zh", "en"],
                   help="确认单语言：zh 中文（默认）/ en 英文")
    p.set_defaults(fn=cmd_spec)

    p = sub.add_parser("probe", help="脏表体检：Excel 列映射报告，低置信度不自动映射")
    p.add_argument("-i", "--input", required=True, help="xlsx / csv")
    p.add_argument("-o", "--output", default=None)
    p.add_argument("--lang", choices=["zh", "en"], default="zh", help="报告语言")
    p.set_defaults(fn=cmd_probe)

    p = sub.add_parser("ask", help="本地检索：规则、算例与文档里的原文")
    p.add_argument("query")
    p.add_argument("--root", default=".")
    p.add_argument("-n", "--top", type=int, default=6)
    p.set_defaults(fn=cmd_ask)

    p = sub.add_parser("calib", help="用真实规划数据校准（对比实际与生成值）")
    p.add_argument("-d", "--data", required=True, help="真实数据 json（单条或数组）")
    p.add_argument("--n-per", type=float, default=2.0, help="每站主变台数")
    p.add_argument("--mw-per-110", type=float, default=46.0, help="110kV 每站供荷 MW")
    p.add_argument("--share110", type=float, default=1.0, help="110kV 承荷比例")
    p.add_argument("--suggest", action="store_true", help="输出参数修正建议")
    p.set_defaults(fn=cmd_calib)

    p = sub.add_parser("dist", help="只算 10kV 配网层配置（出线/无功/接地/终端）")
    p.add_argument("-c", "--config", required=True)
    p.add_argument("--scope", default=None,
                   choices=["urban", "county", "metro"],
                   help="覆盖配置中的口径（不改文件）")
    p.set_defaults(fn=cmd_dist)

    p = sub.add_parser("matrix", help="全套算例 × 规则符合性矩阵（xlsx）")
    p.add_argument("-d", "--dir", required=True, help="算例目录")
    p.add_argument("-o", "--output", default=None, help="输出 xlsx 路径")
    p.set_defaults(fn=cmd_matrix)

    p = sub.add_parser("n1", help="N-1 转带校验（主变 N-1 / 站 N-1）")
    p.add_argument("-c", "--config", required=True, help="方案 json")
    p.add_argument("--n110", type=int, default=None, help="覆盖 110kV 站数，比较不同站数的 N-1")
    p.set_defaults(fn=cmd_n1)

    p = sub.add_parser("tariff", help="损耗电价的分时修正（峰谷加权、峰谷比扫描）")
    p.add_argument("-c", "--config", required=True, help="方案 json")
    p.add_argument("--flat", type=float, default=0.60, help="平价电价 元/kWh，默认 0.60")
    p.add_argument("--ratio", type=float, default=3.0, help="峰谷比，默认 3.0")
    p.set_defaults(fn=cmd_tariff)

    p = sub.add_parser("phasing", help="分期建设的资金时间价值（一次投 vs 分年投的现值差）")
    p.add_argument("-c", "--config", required=True, help="方案 json")
    p.add_argument("--rate", type=float, default=0.06, help="折现率，默认 0.06")
    p.set_defaults(fn=cmd_phasing)

    p = sub.add_parser("zrel", help="分区可靠性（全城一个 SAIDI 是否浪费、分区定档能否成立）")
    p.add_argument("-c", "--config", required=True, help="方案 json")
    p.set_defaults(fn=cmd_zrel)

    p = sub.add_parser("duration", help="停电时长分布：同一个 SAIDI 下的损失差几倍")
    p.add_argument("-c", "--config", required=True, help="算例 json")
    p.set_defaults(fn=cmd_duration)

    p = sub.add_parser("forecast", help="负荷预测四法交叉与容载比窗口（为什么偏差是时序问题）")
    p.add_argument("-c", "--config", required=True, help="算例 json")
    p.add_argument("--pop", type=float, default=None,
                   help="规划人口（万人），默认取算例 population_wan，缺省 30")
    p.set_defaults(fn=cmd_forecast)

    p = sub.add_parser("siting", help="站址：2 座 220kV 是不是几何唯一解")
    p.add_argument("-c", "--config", required=True, help="算例 json")
    p.add_argument("--height", type=float, default=None,
                   help="规划区南北长度（km），默认取算例字段；成果口径按 8")
    p.set_defaults(fn=cmd_siting)

    p = sub.add_parser("gates", help="改一座站要过八道关")
    p.add_argument("-c", "--config", required=True, help="算例 json")
    p.set_defaults(fn=cmd_gates)

    p = sub.add_parser("split35", help="35kV 层能不能补容载比")
    p.add_argument("-c", "--config", required=True, help="算例 json")
    p.set_defaults(fn=cmd_split35)

    p = sub.add_parser("shcompare", help="换一个城市跑一遍：通用性实测")
    p.add_argument("-c", "--config", required=True, help="基准算例 json")
    p.add_argument("--ref", required=True, help="对照算例 json")
    p.set_defaults(fn=cmd_shcompare)

    p = sub.add_parser("landing", help="混配站型落地校核：短路与柜提级")
    p.add_argument("-c", "--config", required=True, help="算例 json")
    p.set_defaults(fn=cmd_landing)

    p = sub.add_parser("mixst", help="容载比的解：错配一座站")
    p.add_argument("-c", "--config", required=True, help="算例 json")
    p.set_defaults(fn=cmd_mixst)

    p = sub.add_parser("peer", help="横向位置：负荷密度与单站供荷分位")
    p.add_argument("-c", "--config", required=True, help="算例 json")
    p.set_defaults(fn=cmd_peer)

    p = sub.add_parser("veto", help="不该花的钱：六笔追加投入的统一结算")
    p.add_argument("-c", "--config", required=True, help="算例 json")
    p.set_defaults(fn=cmd_veto)

    p = sub.add_parser("backtest", help="超支口径辨析（决算/概算、概算/估算、结算/合同）")
    p.add_argument("-c", "--config", required=True, help="方案 json")
    p.set_defaults(fn=cmd_backtest)

    p = sub.add_parser("zoning", help="分区投资分摊与分区时序（能切的只有配网）")
    p.add_argument("-c", "--config", required=True, help="方案 json")
    p.add_argument("--rate", type=float, default=0.06, help="折现率，默认 0.06")
    p.set_defaults(fn=cmd_zoning)

    p = sub.add_parser("relcurve", help="可靠性—经济性曲线（九档配置、最优点、盈亏平衡产电比）")
    p.add_argument("-c", "--config", required=True, help="方案 json")
    p.add_argument("--voell", type=float, default=8.0, help="产电比 元/kWh，默认 8")
    p.set_defaults(fn=cmd_relcurve)

    p = sub.add_parser("selfcheck", help="本方案 × 全部规则的符合性自检表（报审附件）")
    p.add_argument("-c", "--config", default=None, help="单个方案 json（与 -d 二选一）")
    p.add_argument("-d", "--dir", default=None, help="算例目录：批量出一本 xlsx（汇总 + 每方案一页）")
    p.add_argument("-o", "--output", default=None,
                   help="输出路径：.xlsx 出表格、.json 出数据；批量时默认 自检表汇总.xlsx")
    p.add_argument("-s", "--sort", default="name", choices=["name", "dev"],
                   help="批量时的排序：name 按算例名，dev 按最大偏离降序（偏得最狠的排最上）")
    p.set_defaults(fn=cmd_selfcheck)

    p = sub.add_parser("shortfall", help="未达标说明：差多少、补什么、代价在哪一级（客户看的决策页）")
    p.add_argument("-c", "--config", required=True, help="算例 json")
    p.add_argument("-p", "--project", default=None, help="项目名，写进页眉")
    p.add_argument("--lang", choices=["zh", "en"], default="zh", help="输出语言")
    p.add_argument("-o", "--output", default=None, help="输出 .md 路径；不给就打印")
    p.set_defaults(fn=cmd_shortfall)

    p = sub.add_parser("baseline", help="合规基线：公开数据能判几条，跑真实城市样本")
    p.add_argument("-c", "--config", default=None, help="把本方案插进基线一起判（可选）")
    p.add_argument("-p", "--project", default=None, help="本方案名，写进表里")
    p.add_argument("--samples", default=None, help="自定义样本库 json，默认用内置 20 城")
    p.add_argument("--lang", choices=["zh", "en"], default="zh", help="输出语言")
    p.add_argument("-o", "--output", default=None, help="输出 .md 路径；不给就打印")
    p.set_defaults(fn=cmd_baseline)

    p = sub.add_parser("watch", help="规则一变，谁的结论失效（订阅的技术前提）")
    p.add_argument("-c", "--config", required=True, help="算例 json")
    p.add_argument("-s", "--state", default=None, help="状态文件路径，如 .watch.json")
    p.add_argument("-p", "--project", default=None, help="项目名")
    p.add_argument("--lang", choices=["zh", "en"], default="zh", help="输出语言")
    p.add_argument("-o", "--output", default=None, help="输出 .md 路径；不给就打印")
    p.set_defaults(fn=cmd_watch)

    p = sub.add_parser("compare", help="两套参数方案对比（站数/容载比/短路/投资）")
    p.add_argument("-c", "--config", required=True, help="A 方案（基准）")
    p.add_argument("-b", "--other", required=True, help="B 方案（对比）")
    p.add_argument("--line-cost", type=float, default=5000.0,
                   help="每座 220kV 站进出线走廊造价（万元），默认 5000")
    p.set_defaults(fn=cmd_compare)

    p = sub.add_parser("gridfig", help="只出 10kV 配电网网格划分图（A1）")
    p.add_argument("-c", "--config", required=True)
    p.add_argument("-o", "--output", default=None, help="输出 pdf 路径")
    p.add_argument("--scope", default=None,
                   choices=["urban", "county", "metro"],
                   help="覆盖配置中的口径（不改文件）")
    p.set_defaults(fn=cmd_gridfig)

    p = sub.add_parser("sc", help="IEC 60909 短路电流（xlsx 或 json 输入，xlsx 输出）")
    p.add_argument("-i", "--input", default=None, help="网络参数：.xlsx 或 .json")
    p.add_argument("-o", "--output", default=None, help="结果 xlsx 路径")
    p.add_argument("--template", default=None, help="导出空白输入模板 xlsx（可配合 -i 预填算例）")
    p.set_defaults(fn=cmd_sc)

    p = sub.add_parser("build", help="生成全部图纸、报告与清册")
    p.add_argument("-c", "--config", required=True)
    p.add_argument("--scope", default=None,
                   choices=["urban", "county", "metro"],
                   help="覆盖配置中的口径（不改文件）")
    p.add_argument("-o", "--output", default="output")
    p.add_argument("--no-draw", action="store_true", help="跳过图纸")
    p.add_argument("--no-doc", action="store_true", help="跳过报告")
    p.add_argument("--no-xlsx", action="store_true", help="跳过清册")
    p.add_argument("-q", "--quiet", action="store_true")
    p.set_defaults(fn=cmd_build)

    a = ap.parse_args(argv)
    if not getattr(a, "fn", None):
        ap.print_help()
        return
    a.fn(a)


if __name__ == "__main__":
    main()
