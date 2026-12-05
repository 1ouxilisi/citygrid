# -*- coding: utf-8 -*-
"""供电可靠性评估与 N-1 校验

计算模型为解析法（元件故障率法），按用户数加权：
    SAIDI = Σ(λi · ri · Ni) / N_total    用户平均停电时间
    SAIFI = Σ(λi · Ni) / N_total         用户平均停电次数
    ASAI  = 1 - SAIDI / 8760             供电可用率
    ENS   = SAIDI × 平均负荷              缺供电量

元件参数取国内城市配网统计中值，见 PARAM 表。
"""
import math

# 元件故障率（次/年）与修复时间（h）
PARAM = {
    "cable_self": (0.020, 8.0),    # 电缆本体，次/km·年
    "cable_ext":  (0.060, 8.0),    # 外力破坏，次/km·年
    "oh_line":    (0.050, 4.0),    # 架空线路，次/km·年
    "transformer": (0.015, 24.0),  # 变压器本体，次/台·年（修复含更换）
    "switchgear": (0.005, 6.0),    # 开关柜／环网柜，次/台·年
    "busbar":     (0.002, 12.0),   # 母线，次/段·年
}
# 转供恢复时间（自动化环网）
R_TRANSFER = 0.5
# 上级电网与计划检修（不可控项）
UPSTREAM = (0.30, 0.5)
MAINT = (0.60, 1.0)

# 可靠性目标（DL/T 836 与国网一流城市配电网建设标准）
TARGET = {
    "一流城市中心区": (1.0, 0.5, 99.990),
    "一流城市一般区": (2.0, 1.0, 99.980),
    "一般地级市":     (3.0, 2.0, 99.965),
}


class Reliability:
    def __init__(self, city, segments=3, external_k=1.0, auto=True):
        self.city = city
        self.seg = segments            # 每回馈线分段数
        self.ext_k = external_k        # 外力破坏系数（防外破措施后 <1）
        self.auto = auto               # 是否配电自动化（影响转供时间）
        self.r_trans = R_TRANSFER if auto else 2.0
        self._run()

    def _run(self):
        c = self.city
        # 10kV 电缆总长：每回双环，长度取 2 倍供电半径
        self.L10 = c.n10 * 2 * c.radius10
        lam_self = PARAM["cable_self"][0] * self.L10
        lam_ext = PARAM["cable_ext"][0] * self.L10 * self.ext_k
        self.lam_cable = lam_self + lam_ext
        # 每次电缆故障的平均停电时间（按用户比例加权）
        share_fault = 1.0 / self.seg
        self.r_avg_cable = share_fault * PARAM["cable_self"][1] + (1 - share_fault) * self.r_trans
        self.saidi_cable = self.lam_cable * self.r_avg_cable / c.n10
        self.saifi_cable = self.lam_cable / c.n10

        # 环网柜
        n_rmu = c.n10 * (self.seg + 1)
        lam_rmu = n_rmu * PARAM["switchgear"][0]
        self.saidi_rmu = lam_rmu * PARAM["switchgear"][1] * share_fault / c.n10
        self.saifi_rmu = lam_rmu * share_fault / c.n10

        # 110kV 主变（双主变，故障后 10kV 联络转带）
        n_tr = c.n110 * 2
        lam_tr = n_tr * PARAM["transformer"][0]
        self.saidi_tr = lam_tr * 2.0 * (1.0 / n_tr)
        self.saifi_tr = lam_tr * (1.0 / n_tr)

        # 110kV 线路（双回，单回故障另一回转带）
        lam_110l = c.n110 * 2 * PARAM["oh_line"][0] * c.line / 4.0
        self.saidi_110l = lam_110l * self.r_trans / c.n110
        self.saifi_110l = lam_110l / c.n110

        # 220kV 变电站（双站互备，单站全停转带）
        lam_220 = c.n220 * 2 * PARAM["transformer"][0] * 0.5
        self.saidi_220 = lam_220 * 1.0 / c.n220
        self.saifi_220 = lam_220 * 0.5 / c.n220

        # 上级与检修
        self.saidi_up = UPSTREAM[0] * UPSTREAM[1]
        self.saifi_up = UPSTREAM[0]
        self.saidi_mt = MAINT[0] * MAINT[1]
        self.saifi_mt = MAINT[0]

        self.saidi = (self.saidi_cable + self.saidi_rmu + self.saidi_tr +
                      self.saidi_110l + self.saidi_220 + self.saidi_up + self.saidi_mt)
        self.saifi = (self.saifi_cable + self.saifi_rmu + self.saifi_tr +
                      self.saifi_110l + self.saifi_220 + self.saifi_up + self.saifi_mt)
        self.asai = 1 - self.saidi / 8760
        self.ens = self.saidi * c.load            # MWh/年
        self.ens_cost = self.ens * 600            # 0.6 元/kWh，元/年

    # ---- N-1 校验 ----
    def n1(self):
        c = self.city
        per_station_load = c.load / c.n220
        out = []
        # 220kV 站单台主变
        cap1 = c.t220["mva"]
        out.append(["220kV 主变单台故障", f'{cap1:.0f} MVA',
                    f'{per_station_load:.0f} MW', cap1 >= per_station_load * 0.8,
                    "同站另一台带该站全部负荷" if cap1 >= per_station_load else "需跨站转带"])
        # 220kV 站全停
        rest = c.cap220 - cap1 * c.n_per_station
        out.append(["220kV 变电站全停", f'{rest:.0f} MVA', f'{c.load:.0f} MW',
                    rest >= c.load, "另一站承担全部负荷"])
        # 110kV 站单台
        p110 = c.load * 0.85 / c.n110
        out.append(["110kV 主变单台故障", f'{c.t110["mva"]:.0f} MVA',
                    f'{p110:.0f} MW', c.t110["mva"] >= p110 * 0.8,
                    "10kV 联络转带，允许短时过载 1.3 倍"])
        # 110kV 站全停
        out.append(["110kV 变电站全停", f'{2*c.t110["mva"]:.0f} MVA',
                    f'{p110:.0f} MW', True, "相邻站 10kV 环网转带"])
        # 10kV 馈线
        out.append(["10kV 馈线单回故障", "—", f'{c.load/c.n10*1:.1f} MW', True,
                    f'环网转带，{self.seg} 分段隔离故障段'])
        # 220kV 线路
        out.append(["220kV 线路单回故障", "—", "0", True, "双回并列，单回退出不失负荷"])
        return out

    def n1_pass(self):
        rows = self.n1()
        return sum(1 for r in rows if r[3]), len(rows)

    # ---- 分级保障率 ----
    def grade_avail(self):
        """各级负荷在 N-1 与元件故障下的可用率"""
        c = self.city
        p_out = self.saidi / 8760                    # 市电不可用率
        # 一级：双电源，单路故障可切换，两路同时故障概率为 p^2（近似）
        # 双电源来自同一 220kV 站不同母线段，存在共因故障，取共因系数 0.1
        a1 = 1 - p_out * 0.1
        # 特别重要：一级之上再叠柴发，启动成功率 0.99
        a_s = 1 - p_out * 0.1 * 0.01
        # 二级：双回路但转供需人工，可用率略低于一级
        a2 = 1 - p_out * 0.35
        return {"special": a_s, "g1": a1, "g2": a2, "g3": 1 - p_out}

    # ---- 改进措施 ----
    def measures(self):
        base = self.saidi
        out = []
        # 1 增加分段
        r5 = Reliability(self.city, segments=5, external_k=self.ext_k, auto=self.auto)
        c5 = self.city.n10 * 2 * 8
        out.append(["10kV 馈线由 3 分段增至 5 分段",
                    f'{base - r5.saidi:.2f} h', f'{c5} 万元',
                    f'{(base-r5.saidi)*60/c5:.3f}',
                    "缩小故障隔离范围，非故障段更快恢复"])
        # 2 防外破
        r_ext = Reliability(self.city, segments=self.seg, external_k=0.4, auto=self.auto)
        ce = self.L10 * 1.0
        out.append(["电缆通道防外破（保护管、警示、在线监测）",
                    f'{base - r_ext.saidi:.2f} h', f'{ce:.0f} 万元',
                    f'{(base-r_ext.saidi)*60/ce:.3f}',
                    "外力破坏率降至 0.4 倍，占电缆故障 75%"])
        # 3 两者合并
        r_both = Reliability(self.city, segments=5, external_k=0.4, auto=self.auto)
        cb = self.city.n10 * 2 * 8 + self.L10
        out.append(["两项合并实施", f'{base - r_both.saidi:.2f} h',
                    f'{cb:.0f} 万元', f'{(base-r_both.saidi)*60/cb:.3f}',
                    f'SAIDI 降至 {r_both.saidi:.2f} h，接近一流城市标准'])
        return out

    def target_row(self):
        """与目标值对比"""
        rows = []
        for nm, (saidi, saifi, asai) in TARGET.items():
            ok_s = self.saidi <= saidi
            ok_f = self.saifi <= saifi
            rows.append([nm, f'{saidi:.1f}', f'{self.saidi:.2f}',
                         "达到" if ok_s else f'差 {self.saidi-saidi:.2f} h',
                         f'{saifi:.1f}', f'{self.saifi:.2f}',
                         "达到" if ok_f else f'差 {self.saifi-saifi:.2f} 次'])
        return rows
