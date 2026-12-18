# -*- coding: utf-8 -*-
"""A/C/D 三个升级模块的测试：阈值覆盖、脏表体检、本地检索。

共同立场：三处都不许"看起来对"——覆盖必须实跑出结论变化，
体检必须把不确定标出来，检索必须给出文件与行号。
跑：cd <包所在目录> && python3 -m pytest <包名>/tests/test_upgrade.py -q
"""
import importlib
import re
import json
import os
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
_REPO = os.path.dirname(_ROOT)
sys.path.insert(0, os.path.dirname(_ROOT))

_PKG = os.path.basename(_ROOT)
sp = importlib.import_module(_PKG + ".spec")
pb = importlib.import_module(_PKG + ".probe")
ak = importlib.import_module(_PKG + ".ask")
gen = importlib.import_module(_PKG + ".gen")

_EX = os.path.join(_ROOT, "examples", "shanghai_shibei.json")


class TestSpec(unittest.TestCase):
    def test_allowed_excludes_fixed_numbers(self):
        keys = sp.allowed_keys()
        self.assertIn("r220_max2", keys)
        # R04 的上限写死为 40.0，不在可覆盖集合里——改它等于改标准
        self.assertNotIn("40.0", keys)

    def test_parse_basic(self):
        ov = sp.parse("r220_max2 = 2.1")
        self.assertEqual(ov, {"r220_max2": 2.1})

    def test_comments_and_fullwidth(self):
        ov = sp.parse("# 项目专用\nr220_max2 ＝ 2.1  # 总规放宽\n\n")
        self.assertAlmostEqual(ov["r220_max2"], 2.1)

    def test_unknown_symbol_lists_options(self):
        with self.assertRaises(sp.SpecError) as cm:
            sp.parse("r220_max = 2.1")
        msg = str(cm.exception)
        self.assertIn("未知", msg)
        self.assertIn("r220_max2", msg)

    def test_missing_equals(self):
        with self.assertRaises(sp.SpecError) as cm:
            sp.parse("r220_max2 2.1")
        self.assertIn("等号", str(cm.exception))

    def test_non_numeric(self):
        with self.assertRaises(sp.SpecError) as cm:
            sp.parse("r220_max2 = 两点一")
        self.assertIn("不是数字", str(cm.exception))

    def test_empty(self):
        with self.assertRaises(sp.SpecError):
            sp.parse("\n# 只有注释\n")

    def test_impact_flips_rule(self):
        city = gen.City(json.load(open(_EX))).compute()
        flipped = sp.impact(city, {"r220_max2": 2.1})
        ids = [f["id"] for f in flipped]
        self.assertIn("R01a", ids)
        r = [f for f in flipped if f["id"] == "R01a"][0]
        self.assertFalse(r["before_ok"])
        self.assertTrue(r["after_ok"])

    def test_impact_none_when_no_change(self):
        city = gen.City(json.load(open(_EX))).compute()
        self.assertEqual(sp.impact(city, {"r220_max2": 2.0}), [])

    def test_describe_has_basis(self):
        lines = sp.describe({"r220_max2": 2.1})
        self.assertTrue(lines)
        self.assertIn("R01a", lines[0])
        self.assertIn("GB/T", lines[0])


class TestConfirmSheet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.city = gen.City(json.load(open(_EX))).compute()
        cls.md = sp.sheet(cls.city, {"r220_max2": 2.1, "k10_allow": 25},
                          project="测例", version="x.y.z")

    def test_only_deviations_in_table(self):
        self.assertIn("r220_max2", self.md)
        # k10_allow 与默认一致，应移出主表
        self.assertIn("未构成偏离", self.md)
        body = self.md.split("## 未构成偏离")[0]
        self.assertNotIn("k10_allow", body)

    def test_basis_and_value_present(self):
        self.assertIn("GB/T 50293", self.md)
        self.assertIn("2.01", self.md)          # 实测值来自实算
        self.assertIn("不通过 → 通过", self.md)

    def test_signature_block(self):
        self.assertIn("设计方", self.md)
        self.assertIn("委托方", self.md)
        self.assertIn("一式两份", self.md)

    def test_no_deviation_case(self):
        md = sp.sheet(self.city, {}, project="空")
        self.assertIn("未采用任何偏离", md)

    def test_sheet_en_is_fully_english(self):
        """给英文客户的确认单不能夹中文：条款号要写成 Table，括号用半角。"""
        md = sp.sheet(self.city, {"r220_max2": 2.1}, project="P", version="x", lang="en")
        self.assertIn("Project Threshold Confirmation Sheet", md)
        self.assertIn("GB/T 50293—2014 Table 6.2.5", md)
        self.assertIn("fail → pass", md)
        self.assertIn("(R01a)", md)
        self.assertIn("Designer", md)
        self.assertNotIn("表6.2.5", md)
        self.assertNotIn("（R01a）", md)
        self.assertNotIn("通过", md)

    def test_basis_en_strips_chinese_notes(self):
        self.assertEqual(sp._basis_en("GB/T 50293—2014 表6.2.5（220~330kV，7%~12%档 1.7~2.0）"),
                         "GB/T 50293—2014 Table 6.2.5")
        self.assertEqual(sp._basis_en("DL/T 5729—2023（不宜超 800kVA）"), "DL/T 5729—2023")


class TestShortfall(unittest.TestCase):
    """未达标说明：客户看的是"要不要重新立项"，不是 20 行校核表。"""

    @classmethod
    def setUpClass(cls):
        cls.city = gen.City(json.load(open(_EX))).compute()

    def test_every_bad_item_appears(self):
        from citygrid import check, shortfall as sf
        bad = [r for r in check.run(self.city) if not r["ok"]]
        txt = sf.report(self.city)
        self.assertTrue(bad)
        for r in bad:
            self.assertIn(r["id"], txt)

    def test_all_items_have_a_cost_tier(self):
        from citygrid import check, shortfall as sf
        for r in check.run(self.city):
            if not r["ok"]:
                self.assertIn(r["id"], sf.LEVEL, r["id"])

    def test_site_tier_sorts_first(self):
        """先列要动站址的——那一档决定客户要不要重新报批。"""
        from citygrid import shortfall as sf
        txt = sf.report(self.city)
        first_site = min((txt.index(l) for l in ["【站址级】"] if l in txt), default=10**9)
        first_param = min((txt.index(l) for l in ["【参数级】"] if l in txt), default=10**9)
        if first_param < 10**9:
            self.assertLess(first_site, first_param)

    def test_no_fix_is_stated_as_no_fix(self):
        """容载比超上限没有物理补法，不能含糊写成"改进建议"。"""
        from citygrid import shortfall as sf
        txt = sf.report(self.city)
        self.assertIn("无物理补法", txt)
        self.assertIn("N-1", txt)

    def test_en_page_has_no_cjk(self):
        from citygrid import shortfall as sf
        txt = sf.report(self.city, lang="en", project="上海市北")
        self.assertIn("What this design does not meet", txt)
        self.assertIn("Cost tier", txt)
        self.assertIn("**Site**", txt)
        # 项目名是中文时整页仍不能出现中文
        self.assertIsNone(re.search(r"[\u4e00-\u9fff]", txt))

    def test_counts_add_up(self):
        from citygrid import shortfall as sf
        total, bad, hard, soft, info = sf.counts(self.city)
        self.assertEqual(hard + soft + info, bad)
        self.assertLessEqual(bad, total)


class TestReply(unittest.TestCase):
    """邮件草稿：结构固定、数字可追、不乱加形容词。"""

    @classmethod
    def setUpClass(cls):
        cls.city = gen.City(json.load(open(_EX))).compute()
        cls.rp = importlib.import_module(_PKG + ".reply")
        cls.ck = importlib.import_module(_PKG + ".check")
        cls.issues = cls.ck.run(cls.city)
        cls.sm = cls.ck.summary(cls.issues)

    def _en(self, **kw):
        return self.rp.draft(self.city, self.issues, self.sm, lang="en", **kw)

    def test_en_has_no_chinese_items(self):
        txt = self._en(project="Shibei")
        for i in self.issues:
            if not i["ok"]:
                self.assertNotIn("母线短路电流", txt)
        self.assertIn("short-circuit current", txt)

    def test_zh_keeps_chinese(self):
        txt = self.rp.draft(self.city, self.issues, self.sm, lang="zh")
        self.assertIn("母线短路电流", txt)
        self.assertIn("限值", txt)

    def test_subject_counts_match(self):
        txt = self._en()
        self.assertIn("19 items, %d to address" % self.sm["fail"], txt)

    def test_limit_truncates(self):
        txt = self._en(limit=1)
        self.assertIn("remaining 7 items", txt)

    def test_no_test_count_unless_given(self):
        txt = self._en()
        self.assertIn("full suite", txt)
        self.assertNotIn("289", txt)

    def test_test_count_whitelisted(self):
        txt = self._en(tests=289)
        self.assertIn("289 tests", txt)

    def test_verify_section_present(self):
        txt = self._en()
        self.assertIn("How to verify this yourself", txt)
        self.assertIn("citygrid check", txt)


class TestJob(unittest.TestCase):
    """一件活跑完：文件夹 -> 交付目录。重点是缺什么要明说，不装作做完了。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.empty = os.path.join(cls.tmp, "empty")
        os.makedirs(cls.empty)

        cls.full = os.path.join(cls.tmp, "full")
        os.makedirs(cls.full)
        jb = importlib.import_module(_PKG + ".job")
        cls.jb = jb

        from openpyxl import Workbook
        wb = Workbook()
        wb.active.append(["母线", "电压(kV)", "Uk%"])
        wb.active.append(["A站", 110, 10.5])
        wb.save(os.path.join(cls.full, "客户来表.xlsx"))
        with open(os.path.join(cls.full, "override.txt"), "w", encoding="utf-8") as f:
            f.write("r220_max2 = 2.1\n")
        import shutil
        shutil.copy(_EX, os.path.join(cls.full, "city.json"))
        cls.outdir = os.path.join(cls.tmp, "out")
        cls.res = jb.run(cls.full, cls.outdir, project="测例")

    def test_plan_reports_missing(self):
        p = self.jb.plan(self.empty)
        whys = [s["why"] for s in p["steps"]]
        self.assertTrue(all(w for w in whys))     # 三样都缺，逐条说缺什么

    def test_plan_ready(self):
        p = self.jb.plan(self.full)
        self.assertTrue(all(not s["why"] for s in p["steps"]))

    def test_products_written(self):
        names = [os.path.basename(f) for f in self.res["files"]]
        self.assertIn("00-交付清单.md", names)
        self.assertIn("01-体检报告.md", names)
        self.assertIn("02-阈值确认单.md", names)
        self.assertIn("03-校核说明.md", names)

    def test_pending_flags_unsigned(self):
        self.assertTrue(any("未签字" in x for x in self.res["pending"]))

    def test_qc_catches_banned_word(self):
        qc = self.jb.qc_check([("a.md", "这是行业最优的方案。")])
        b2 = [q for q in qc if q["id"] == "B2"][0]
        self.assertFalse(b2["ok"])
        self.assertIn("a.md:1", b2["hits"][0])

    def test_qc_catches_missing_version(self):
        qc = self.jb.qc_check([("a.md", "没有任何版本号的文档")])
        a5 = [q for q in qc if q["id"] == "A5"][0]
        self.assertFalse(a5["ok"])

    def test_bad_override_does_not_stop_rest(self):
        bad = os.path.join(self.tmp, "bad")
        os.makedirs(bad, exist_ok=True)
        import shutil
        shutil.copy(_EX, os.path.join(bad, "city.json"))
        with open(os.path.join(bad, "override.txt"), "w", encoding="utf-8") as f:
            f.write("不存在的符号 = 1\n")
        r = self.jb.run(bad, os.path.join(self.tmp, "badout"), project="x")
        self.assertTrue(any("覆盖表" in e for e in r["errors"]))
        names = [os.path.basename(f) for f in r["files"]]
        self.assertIn("03-校核说明.md", names)   # 其余步骤照跑

    def test_empty_folder_survives(self):
        r = self.jb.run(self.empty, os.path.join(self.tmp, "emptyout"))
        self.assertEqual(r["errors"], [])
        self.assertIn("00-交付清单.md",
                      [os.path.basename(f) for f in r["files"]])


class TestProbe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "短路计算"
        ws.append(["110kV母线短路电流计算表（2016版）"])
        ws.append([])
        ws.append(["序号", "母线名称", "电压(kV)", "系统短路容量MVA",
                   "主变容量(MVA)", "Uk%", "Ik''(kA)", "备注"])
        for row in ([1, "A站", 110, 5000, 50, 10.5, 27.8, ""],
                    [2, "B站", 110, 4800, 50, 10.5, 26.1, "改造"]):
            ws.append(row)
        cls.path = os.path.join(tempfile.mkdtemp(), "dirty.xlsx")
        wb.save(cls.path)

    def test_header_skips_title_row(self):
        res = pb.scan(pb.read_table(self.path)["短路计算"])
        self.assertEqual(res["header"], 2)

    def test_field_guesses(self):
        cols = pb.scan(pb.read_table(self.path)["短路计算"])["cols"]
        by_name = {c["name"]: c for c in cols}
        self.assertEqual(by_name["电压(kV)"]["field"], "voltage_kv")
        self.assertEqual(by_name["电压(kV)"]["conf"], "H")
        self.assertEqual(by_name["主变容量(MVA)"]["field"], "mva")
        self.assertEqual(by_name["Uk%"]["field"], "uk_pct")
        self.assertEqual(by_name["Ik''(kA)"]["field"], "ik_ka")

    def test_unknown_column_low(self):
        cols = pb.scan(pb.read_table(self.path)["短路计算"])["cols"]
        note = [c for c in cols if c["name"] == "备注"][0]
        self.assertEqual(note["conf"], "L")
        self.assertIsNone(note["field"])

    def test_volt_ampere_confusion_warned(self):
        """列名写 V、值在几百上千：必须提示可能是伏特不是千伏。"""
        rows = [["母线", "电压(V)"], ["A", 110000], ["B", 110000]]
        cols = pb.scan(rows)["cols"]
        volt = [c for c in cols if c["name"] == "电压(V)"][0]
        self.assertEqual(volt["field"], "voltage_kv")
        self.assertTrue(any("伏特" in w for w in volt["warn"]))

    def test_report_marks_pending(self):
        txt = pb.report(self.path)
        self.assertIn("待确认", txt)
        self.assertIn("备注", txt)
        self.assertIn("置信度", txt)

    def test_empty_sheet_safe(self):
        self.assertEqual(pb.scan([])["cols"], [])

    def test_english_generic_columns_not_guessed(self):
        """Parameter / Value / Name 是泛用词，不能因为含字母 r 就被判成电阻。"""
        rows = [["Parameter", "Value", "Name"], ["un_kv", 10, "grid A"], ["c_max", 1.1, "grid B"]]
        cols = pb.scan(rows)["cols"]
        for c in cols:
            self.assertIsNone(c["field"], c["name"])
            self.assertEqual(c["conf"], "L", c["name"])

    def test_ssc_goes_to_short_circuit_capacity(self):
        """IEC 60909 里系统短路容量写 Ssc，不是变压器容量。"""
        rows = [["Name", "Ssc_MVA", "Sr_MVA"], ["grid A", 5000, 50], ["grid B", 6000, 63]]
        cols = {c["name"]: c for c in pb.scan(rows)["cols"]}
        self.assertEqual(cols["Ssc_MVA"]["field"], "sk_mva")
        self.assertEqual(cols["Sr_MVA"]["field"], "mva")

    def test_report_en_all_english(self):
        """客户发的是英文表，24 小时内回他的报告也必须是英文。"""
        txt = pb.report(self.path, en=True)
        self.assertIn("Input sheet health check", txt)
        self.assertIn("To confirm", txt)
        self.assertIn("## Verdict", txt)
        self.assertNotIn("待确认", txt)
        self.assertNotIn("置信度", txt)
        self.assertNotIn("## 结论", txt)

    def test_guess_en_reasons_have_no_cjk(self):
        field, conf, why, warn = pb.guess("Ssc_MVA", [5000, 6000], en=True)
        self.assertEqual(field, "sk_mva")
        self.assertTrue(why)
        for w in why + warn:
            self.assertIsNone(re.search(r"[\u4e00-\u9fff]", w), w)

    def test_text_field_reaches_high(self):
        """母线是文字型字段，拿不到值域加分，之前永远停在待确认。"""
        rows = [["Bus", "Comment"], ["BUS-A", "x"], ["BUS-B", "y"]]
        cols = {c["name"]: c for c in pb.scan(rows)["cols"]}
        self.assertEqual(cols["Bus"]["field"], "bus")
        self.assertEqual(cols["Bus"]["conf"], "H")

    def test_single_letter_alias_needs_whole_word(self):
        """单字母别名只认整词：'Parameter' 里的 r 不算 R 列。"""
        rows = [["Bus", "R_ohm", "X_ohm"], ["A", 0.12, 0.08], ["B", 0.15, 0.09]]
        cols = {c["name"]: c for c in pb.scan(rows)["cols"]}
        self.assertEqual(cols["R_ohm"]["field"], "r_ohm")
        self.assertEqual(cols["X_ohm"]["field"], "x_ohm")
        self.assertEqual(cols["Bus"]["field"], "bus")


class TestAsk(unittest.TestCase):
    def test_hits_rule(self):
        hits = ak.search("容载比 上限", _REPO)
        self.assertTrue(hits)
        text = ak.render("容载比 上限", hits)
        self.assertIn("rules.json", text)

    def test_line_numbers(self):
        hits = ak.search("变压器阻抗校正", _REPO)
        self.assertTrue(hits)
        self.assertTrue(any(d["line"] > 0 for _, d in hits))

    def test_stopword_not_noisy(self):
        """只由疑问词组成的查询不该命中一堆标题。"""
        hits = ak.search("为什么", _REPO)
        self.assertLessEqual(len(hits), 1)

    def test_no_hit_message(self):
        hits = ak.search("zzz_不存在的词_zzz", _REPO)
        self.assertEqual(hits, [])
        self.assertIn("没有命中", ak.render("zzz", hits))




class TestBaseline(unittest.TestCase):
    """合规基线：判不了的必须明说，近似必须标偏差方向。"""

    def setUp(self):
        from citygrid import compliance_baseline as cb
        self.cb = cb
        self.rows = cb.load()

    def test_samples_present(self):
        self.assertGreaterEqual(len(self.rows), 10)

    def test_only_judgeable_rules_emitted(self):
        for a in self.cb.table():
            for r in a["rows"]:
                self.assertIn(r["id"], self.cb.JUDGEABLE)

    def test_not_judgeable_disjoint(self):
        ids = {x[0] for x in self.cb.NOT_JUDGEABLE}
        self.assertFalse(ids & set(self.cb.JUDGEABLE))
        self.assertEqual(len(ids) + len(self.cb.JUDGEABLE), 19)

    def test_missing_data_not_judged(self):
        """没有 cap220 的城市不该产出 R01a 判定——不许拿 0 顶替。"""
        for a in self.cb.table():
            has = [r for r in a["rows"] if r["id"] == "R01a"]
            if has:
                self.assertIsNotNone(a["peak_mw"])

    def test_coverage_sorted_and_ranged(self):
        cov = self.cb.coverage()
        self.assertEqual(len(cov), 8)
        for c in cov:
            self.assertGreaterEqual(c["rate"], 0.0)
            self.assertLessEqual(c["rate"], 1.0)
        rates = [c["rate"] for c in cov]
        self.assertEqual(rates, sorted(rates))

    def test_report_states_boundary(self):
        txt = self.cb.report()
        self.assertIn("覆盖率", txt)
        self.assertIn("没有判的部分", txt)

    def test_report_en_no_cjk_after_split(self):
        txt = self.cb.report(lang="en")
        self.assertIn("Public data coverage", txt)
        self.assertNotIn("覆盖率", txt)

    def test_approx_warning_for_average_station(self):
        """平均站型近似的两条规则必须在注意项里点名，不能只写『约』。"""
        txt = self.cb.report()
        self.assertIn("平均站型近似", txt)
        self.assertIn("真实情况比表上更差", txt)

    def test_density_band_by_scope(self):
        county = {"name": "x县", "scope": "县域", "area_km2": 2000, "peak_mw": 200}
        a = self.cb.audit(county)
        den = [r for r in a["rows"] if r["id"] == "R03"][0]
        self.assertAlmostEqual(den["value"], 0.1, places=6)
        self.assertTrue(den["ok"])

    def test_scope_mix_refuses_ranking_claim(self):
        """混口径时报告必须自己声明中位数没有意义。"""
        txt = self.cb.report()
        self.assertIn("混合样本上没有意义", txt)



class TestWatch(unittest.TestCase):
    """订阅的机械部分：只报变化，不报「我算了一遍」。"""

    def setUp(self):
        from citygrid import watch as ow
        self.ow = ow

    def test_fingerprint_stable(self):
        a = self.ow.fingerprint({"peak_mw": 100}, version="1.0")
        b = self.ow.fingerprint({"peak_mw": 100}, version="1.0")
        self.assertEqual(a, b)

    def test_fingerprint_key_order_irrelevant(self):
        a = self.ow.fingerprint({"a": 1, "b": 2}, version="1.0")
        b = self.ow.fingerprint({"b": 2, "a": 1}, version="1.0")
        self.assertEqual(a, b)

    def test_fingerprint_tracks_params(self):
        a = self.ow.fingerprint({"peak_mw": 100}, version="1.0")
        b = self.ow.fingerprint({"peak_mw": 101}, version="1.0")
        self.assertNotEqual(a, b)

    def test_fingerprint_tracks_code_version(self):
        """修一个判定 bug 会改结论而参数和规则都没动，所以版本必须进指纹。"""
        a = self.ow.fingerprint({"peak_mw": 100}, version="2.52.0")
        b = self.ow.fingerprint({"peak_mw": 100}, version="2.53.0")
        self.assertNotEqual(a, b)

    def _row(self, ok, v):
        return {"id": "R03", "item": "负荷密度", "value": v, "min": 3, "max": 15, "ok": ok}

    def test_diff_worse(self):
        d = self.ow.diff(self.ow.snapshot([self._row(True, 14.6)]),
                         self.ow.snapshot([self._row(False, 14.6)]))
        self.assertEqual(len(d["worse"]), 1)
        self.assertTrue(self.ow.changed(d))

    def test_diff_moved_only(self):
        d = self.ow.diff(self.ow.snapshot([self._row(True, 14.6)]),
                         self.ow.snapshot([self._row(True, 14.7)]))
        self.assertEqual(len(d["moved"]), 1)
        self.assertFalse(d["worse"])

    def test_diff_added_removed(self):
        old = self.ow.snapshot([self._row(True, 5)])
        new = self.ow.snapshot([{"id": "R02", "item": "110kV 容载比", "value": 1.9,
                                 "min": 1.9, "max": 2.1, "ok": True}])
        d = self.ow.diff(old, new)
        self.assertEqual([r["id"] for r in d["removed"]], ["R03"])
        self.assertEqual([r["id"] for r in d["added"]], ["R02"])

    def test_report_distinguishes_same_input_from_recomputed(self):
        """「指纹没变」和「输入变了但结论没变」必须分开说，否则第二句是假的。"""
        empty = {k: [] for k in ("worse", "better", "moved", "added", "removed")}
        same = self.ow.report("abc", "abc", empty)
        self.assertIn("指纹没变", same)
        re_ = self.ow.report("new", "old", empty, n_items=19)
        self.assertIn("输入变了", re_)
        self.assertIn("19 项全部重算", re_)

    def test_report_never_fabricates_count(self):
        """没传条数时不许编一个数字出来。"""
        empty = {k: [] for k in ("worse", "better", "moved", "added", "removed")}
        txt = self.ow.report("new", "old", empty)
        self.assertIn("全部", txt)
        self.assertNotIn("19 项", txt)



class TestSyncCountsGuard(unittest.TestCase):
    """数字同步脚本必须分得清「当前断言」和「历史叙述」。"""

    def _mod(self):
        import importlib.util
        path = os.path.join(_REPO, "scripts", "sync_counts.py")
        spec = importlib.util.spec_from_file_location("sync_counts", path)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m

    def test_replaces_current_claim(self):
        txt = self._mod()._apply("共 301 项测试，全部可复跑。", 329)
        self.assertIn("329 项测试", txt)
        self.assertNotIn("301", txt)

    def test_protects_historical_narrative(self):
        """「当时写死了 281、实际跑 310」讲的是过去，改成 329 就是篡改叙述。"""
        line = "- 交付清单写死了「期望 281 passed」，实际跑是 310。 <!-- sync:skip -->"
        out = self._mod()._apply(line, 329)
        self.assertIn("281", out)
        self.assertIn("310", out)

    def test_english_pattern_too(self):
        txt = self._mod()._apply("It ships 301 tests today.", 329)
        self.assertIn("329 tests", txt)



class TestReadmeCounts(unittest.TestCase):
    """README 里写给客户的计数必须等于仓库真值：子命令数、规则数。

    这两个数此前各自漂过：README 写「20 个子命令」时 --help 已是 37 个；
    写「内置 19 条规则」时 rules.json 已 20 条。文案说 20、客户一敲 --help 看到 37，
    是那种不用跑就知道「对不上」的错。
    """

    def _readme(self):
        with open(os.path.join(_REPO, "README.md"), encoding="utf-8") as f:
            return f.read()

    def _n_subcommands(self):
        import contextlib
        import io
        cli = importlib.import_module(_PKG + ".cli")
        buf = io.StringIO()
        old = os.environ.get("COLUMNS")
        os.environ["COLUMNS"] = "260"
        try:
            with contextlib.redirect_stdout(buf):
                with self.assertRaises(SystemExit):
                    cli.main(["--help"])
        finally:
            if old is None:
                os.environ.pop("COLUMNS", None)
            else:
                os.environ["COLUMNS"] = old
        m = re.search(r"\{([a-z0-9,-]+)\}", buf.getvalue())
        return len(m.group(1).split(","))

    def test_subcommand_count_matches_cli(self):
        n = self._n_subcommands()
        text = self._readme()
        self.assertIn("命令行共 %d 个子命令" % n, text)
        self.assertIn("# %d 个子命令" % n, text)

    def test_rule_count_matches_rules_json(self):
        with open(os.path.join(_ROOT, "rules.json"), encoding="utf-8") as f:
            n = len(json.load(f)["rules"])
        self.assertIn("内置 %d 条规则" % n, self._readme())


class TestPublishedChecks(unittest.TestCase):
    """对外四个面上写的测试数，得能被正则抓到；站点的旧数字，得能被扫出来。

    抓不到就等于没人管——274 在站点上活了三个月，就是因为没有东西去读它。
    """

    SAMPLES = {
        "GitHub About": ("20 rule clauses, 332 tests, four real districts.", 332),
        "站点首屏 stats": ('<b>332</b><span>citygrid 自动化测试</span>', 332),
        "站点章节导语": ("从 332 项测试的电网规划工具", 332),
        # 首页别的卡片也有 metric（8000 段语料排在前面），正则得认准 citygrid 那格
        "站点项目卡 metric": ('<div class="metric"><b>8000</b><span>段语料</span></div>'
                         '<div class="metric"><b>332</b><span>项自动化测试</span></div>', 332),
    }

    def _mod(self):
        import importlib.util
        path = os.path.join(_REPO, "scripts", "check_published.py")
        spec = importlib.util.spec_from_file_location("check_published", path)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m

    def test_each_pattern_matches_its_surface(self):
        mod = self._mod()
        pats = {name: pat for name, _kind, pat in mod.CHECKS}
        for name, (text, want) in self.SAMPLES.items():
            m = re.search(pats[name], text)
            self.assertIsNotNone(m, name)
            self.assertEqual(int(m.group(1)), want, name)

        # 过期数字守卫：旧数要被抓到，正确的数、工程量、base64 都不能误报。
        # 274 这个数在站点上活了三个月，因为没有任何东西会去读它。
        self.assertTrue(mod.stale_hits("95-case eval + 274 regression tests"))
        self.assertTrue(mod.stale_hits("95 条评测集 + 274 项回归这一档"))
        self.assertTrue(mod.stale_hits("citygrid 2.53.0"))
        self.assertEqual(mod.stale_hits("95-case eval + 307 regression tests"), [])
        self.assertEqual(mod.stale_hits("335 tests behind it, 20 clauses"), [])
        self.assertEqual(mod.stale_hits("10kV 出线 333.3 MW"), [])
        self.assertEqual(mod.stale_hits("data:image/png;base64,AAA274AAA"), [])

        # 死文件检测：没人链接的页面要被抓出来，声明过理由的不算。
        pages = {
            "index.html": '<a href="./a.html">a</a><a href="https://x">out</a>',
            "a.html": "<p>linked</p>",
            "b.html": "<p>orphan with 274 项回归</p>",
            "resume-zh.html": "<p>build source</p>",
        }
        files = list(pages) + ["portfolio.pdf"]
        self.assertEqual(mod.orphans(pages, files), ["b.html"])

        # 内嵌下载包：base64 整段被摘掉了，里面那份 README 的旧数得单独扫。
        import base64 as _b64
        import io as _io
        import zipfile as _zip
        buf = _io.BytesIO()
        with _zip.ZipFile(buf, "w") as z:
            z.writestr("citygrid/README.md", "Source, the 333 tests and the CLI")
            z.writestr("outputs/a.txt", "Ik'' = 38.08 kA")
        embed = 'data:application/zip;base64,' + _b64.b64encode(buf.getvalue()).decode()
        self.assertEqual(mod.zip_hits(embed), [("citygrid/README.md", "333 tests")])

        buf2 = _io.BytesIO()
        with _zip.ZipFile(buf2, "w") as z:
            z.writestr("citygrid/README.md", "Source, the 335 tests and the CLI")
        embed2 = 'data:application/zip;base64,' + _b64.b64encode(buf2.getvalue()).decode()
        self.assertEqual(mod.zip_hits(embed2), [])

        # 上游漂移：读 lcg 的三个句式，和读站点上对应写法的正则。
        # 上游 README 一改句式，这里先炸，而不是等线上数字过期三个月。
        self.assertEqual(
            re.search(r"pytest`?\s*\*\*(\d+)\*\*\s*项全绿", "`pytest` **316** 项全绿").group(1), "316"
        )
        self.assertEqual(re.search(r'^version\s*=\s*"([^"]+)"', 'version = "0.19.11"', re.M).group(1), "0.19.11")
        pat = dict((p, pat) for p, pat, _k, _l in mod.CLAIMS)["index.html"]
        self.assertEqual(re.search(pat, "316 项 pytest（v0.19.11）").groups(), ("316", "0.19.11"))


if __name__ == "__main__":
    unittest.main()

class TestDxfOutput:
    """图纸同时出 DXF：CAD 交付靠它，坏了 Premium 那档就交不出东西。"""

    def test_pdf_writes_dxf_sibling(self, tmp_path):
        import ezdxf
        from citygrid.drawlib import Sheet

        s = Sheet(100, 80, name="测试图", no="T-01")
        s.line(10, 10, 90, 70)
        s.text(20, 20, "测试", h=3)
        pdf = tmp_path / "t.pdf"
        s.to_pdf(str(pdf))
        dxf = tmp_path / "t.dxf"
        assert dxf.exists(), "to_pdf 没顺带写出 DXF"
        doc = ezdxf.readfile(str(dxf))
        assert len(doc.modelspace()) > 0
        assert doc.header["$INSUNITS"] == 4  # 毫米

    def test_env_switch_turns_it_off(self, tmp_path, monkeypatch):
        from citygrid.drawlib import Sheet

        monkeypatch.setenv("CITYGRID_NO_DXF", "1")
        s = Sheet(100, 80, name="测试图", no="T-02")
        s.line(10, 10, 90, 70)
        s.to_pdf(str(tmp_path / "n.pdf"))
        assert not (tmp_path / "n.dxf").exists()
