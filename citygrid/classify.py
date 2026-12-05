# -*- coding: utf-8 -*-
"""负荷分级与应急电源配置

依据 GB 50052—2009《供配电系统设计规范》第 3 章：
  一级负荷中特别重要负荷 —— 中断供电将发生中毒、爆炸、火灾，或造成
                              人身伤亡、重大设备损坏、重大经济损失
  一级负荷               —— 中断供电将造成人身伤害、重大设备损坏、
                              重大经济损失、公共场所秩序严重混乱
  二级负荷               —— 中断供电将造成较大设备损坏、较大经济损失、
                              公共场所秩序混乱
  三级负荷               —— 不属于一级和二级的电力负荷
"""
import math

# 各功能区各级负荷占该区规划负荷的比例（工程经验取值范围）
# special ⊂ g1；g3 = 1 - g1 - g2
SHARES = {
    "residential": {"special": .005, "g1": .085, "g2": .220, "fire": .015},
    "commercial":  {"special": .030, "g1": .230, "g2": .350, "fire": .030},
    "industrial":  {"special": .050, "g1": .300, "g2": .300, "fire": .020},
    "mixed":       {"special": .060, "g1": .240, "g2": .320, "fire": .025},
}

# 消防负荷与特别重要负荷的同时系数（火灾时部分特别重要负荷可暂时退出）
K_FIRE = 0.8
# 柴油发电机组降容系数（海拔、进排气、老化）
K_DERATE = 0.8
# 常用机组标准容量（kW）
GENSET = [400, 500, 630, 800, 1000, 1250, 1600, 2000]


def _kind(d):
    """从分区描述里推断功能类型"""
    t = (d.get("type") or d.get("name") or "").lower()
    if t.startswith("res") or any(k in t for k in ("住", "居")):
        return "residential"
    if t.startswith("com") or any(k in t for k in ("商", "办公", "business")):
        return "commercial"
    if t.startswith("ind") or any(k in t for k in ("产", "工业", "制造")):
        return "industrial"
    return "mixed"


class Classify:
    """按分区计算各级负荷、柴发容量与台数"""

    def __init__(self, city):
        self.city = city
        self.rows = []          # 分区明细
        self.total = {}         # 汇总
        self.gen = {}           # 柴发结果
        self._run()

    def _run(self):
        c = self.city
        tot = {"load": 0.0, "special": 0.0, "g1": 0.0, "g2": 0.0, "g3": 0.0, "fire": 0.0}
        for d in c.ds:
            ld = d["area_km2"] * d["density"] * c.sim
            k = _kind(d)
            s = SHARES[k]
            sp = ld * s["special"]
            g1 = ld * s["g1"]
            g2 = ld * s["g2"]
            g3 = ld - g1 - g2
            fr = ld * s["fire"]
            self.rows.append({
                "name": d["name"], "kind": k, "load": ld,
                "special": sp, "g1": g1, "g2": g2, "g3": g3,
                "fire": fr, "p1": g1 / ld if ld else 0,
            })
            tot["load"] += ld
            tot["special"] += sp
            tot["g1"] += g1
            tot["g2"] += g2
            tot["g3"] += g3
            tot["fire"] += fr
        self.total = tot
        self._genset()

    def _genset(self):
        """柴发：承担特别重要负荷 + 消防负荷（考虑同时系数），分站配置"""
        t = self.total
        p_need = t["special"] + t["fire"] * K_FIRE      # MW
        s_need = p_need / K_DERATE                       # 装机有功 MW
        # 配置点：110kV 站各设一处柴发机房 + 2 处重要用户独立机房
        n_site = max(2, self.city.n110) + 2
        per_site = s_need / n_site                       # 每处需承担 MW
        unit_kw = next((u for u in GENSET if u / 1000 * 2 >= per_site), GENSET[-1])
        n_unit = math.ceil(per_site / (unit_kw / 1000))  # 每处台数（至少 1+1）
        n_unit = max(2, n_unit)
        inst = n_site * n_unit * unit_kw / 1000          # 总装机 MW
        self.gen = {
            "p_need": p_need, "s_need": s_need, "n_site": n_site,
            "per_site": per_site, "unit_kw": unit_kw, "n_unit": n_unit,
            "n_total": n_site * n_unit, "inst": inst,
            "reserve": inst / s_need - 1 if s_need else 0,
            "fuel_h": 8,                                  # 储油保证时间
            "oil_t": inst * 1000 * 0.21 * 8 / 1000,      # 0.21 kg/kWh × 8h
        }

    # ---------- 表格数据 ----------
    def rows_table(self):
        out = []
        for r in self.rows:
            out.append([r["name"], f'{r["load"]:.1f}',
                        f'{r["special"]:.2f}', f'{r["g1"]:.1f}',
                        f'{r["g2"]:.1f}', f'{r["g3"]:.1f}', f'{r["p1"]*100:.0f}%'])
        t = self.total
        out.append(["合计", f'{t["load"]:.1f}', f'{t["special"]:.2f}',
                    f'{t["g1"]:.1f}', f'{t["g2"]:.1f}', f'{t["g3"]:.1f}',
                    f'{t["g1"]/t["load"]*100:.0f}%'])
        return out

    def summary(self):
        t = self.total
        return [
            ["一级负荷中特别重要负荷", f'{t["special"]:.2f}', f'{t["special"]/t["load"]*100:.1f}%',
             "双电源 + 自备应急电源（柴发/UPS），切换 ≤ 15s"],
            ["一级负荷", f'{t["g1"]:.2f}', f'{t["g1"]/t["load"]*100:.1f}%',
             "双电源，末级自动切换，切换 ≤ 0.5s（ATSE）"],
            ["二级负荷", f'{t["g2"]:.2f}', f'{t["g2"]/t["load"]*100:.1f}%',
             "双回路，手动/自动切换，允许短时中断"],
            ["三级负荷", f'{t["g3"]:.2f}', f'{t["g3"]/t["load"]*100:.1f}%',
             "单电源单回路，不设备用"],
            ["消防负荷（含于一、二级）", f'{t["fire"]:.2f}', f'{t["fire"]/t["load"]*100:.1f}%',
             "双电源末级切换 + 柴发保障，火灾时优先"],
        ]
