# -*- coding: utf-8 -*-
"""需求响应与灵活性资源

可调资源按类型盘点，削峰能力按可实现率折算。
经济性对比：需求响应替代单位容量成本 vs 电网侧单位容量投资。
"""
import math


def day_curve(h, kind="load"):
    """标幺日曲线，h 为 0~24 小时"""
    if kind == "load":
        v = 0.62 + 0.30 * math.exp(-((h - 10) / 3.0) ** 2) \
            + 0.38 * math.exp(-((h - 20) / 3.2) ** 2)
        return min(1.0, v)
    if kind == "pv":
        if h <= 6 or h >= 18:
            return 0.0
        return 0.80 * math.sin(math.pi * (h - 6) / 12)
    return 0.0


class DR:
    def __init__(self, city, green, ev_count=50000, dr_cost=2500):
        self.city = city
        self.green = green
        self.ev_count = ev_count
        self.dr_cost = dr_cost         # 元/kW（设备+激励，全寿命）
        self._run()

    def _run(self):
        c = self.city
        peak = c.load
        # 空调：占最大负荷 35%，可调 15%
        self.ac = peak * 0.35
        self.ac_flex = self.ac * 0.15
        # 电动汽车：7kW 桩，同时率 0.3，可调 50%
        self.ev = self.ev_count * 7 / 1000 * 0.30
        self.ev_flex = self.ev * 0.35
        # 工业可中断：产业区负荷 10%
        ind = sum(d["area_km2"] * d["density"] * c.sim for d in c.ds
                  if (d.get("type") or "").startswith("ind"))
        self.ind = ind
        self.ind_flex = ind * 0.10
        # 数据中心（柴发+UPS 冗余可调）
        self.dc_flex = 5.0
        # 储能
        self.st = self.green.st_p

        self.items = [
            ("空调负荷", self.ac, self.ac_flex, "温度设定上调 1~2℃，15% 可调"),
            ("电动汽车", self.ev, self.ev_flex, f'{self.ev_count/1e4:.0f} 万辆，7kW 桩，同时率 0.3，35% 可调'),
            ("工业可中断", self.ind, self.ind_flex, "产业区负荷 10%，提前通知 30min"),
            ("数据中心", 0, self.dc_flex, "柴发与 UPS 冗余容量短时支撑"),
            ("用户侧储能", self.st, self.st, "充电时段可调，放电时段固定"),
        ]
        self.flex_sum = sum(x[2] for x in self.items)
        self.real = 0.50                        # 可实现率
        self.cut = self.flex_sum * self.real    # 削峰能力
        self.cut_rate = self.cut / peak
        self.fill = self.cut * 0.6              # 填谷能力（约削峰的 60%）

        # 经济性
        self.grid_unit = c.cost                 # 9073 元/kW
        self.save_unit = self.grid_unit - self.dr_cost
        self.save = self.cut * 1000 * self.save_unit / 1e4   # 万元
        self.station_equiv = self.cut / 46.0    # 折合 110kV 站座数（每站供 46MW）
        # 尖峰削减后的有效负荷
        self.eff_load = peak - self.cut
        self.r220_new = c.cap220 / self.eff_load

        # 与光伏反送匹配
        self.match = min(self.fill * 2, self.green.reverse)
        self.match_rate = self.match / self.green.reverse if self.green.reverse else 0

    def curve(self):
        """返回 24 小时四条曲线的标幺值"""
        c = self.city
        out = []
        for h in range(0, 25):
            ld = day_curve(h, "load")
            pv = day_curve(h, "pv") * (self.green.pv_cap / c.load)
            net = ld - pv
            # DR 修正：净负荷高峰削 cut_rate，谷时填 fill_rate
            dr = net
            if net > 0.85:
                dr = net - self.cut_rate
            elif net < 0.72:
                dr = net + self.fill / c.load / 3.0
            out.append((h, ld, pv, net, dr))
        return out

    def table(self):
        rows = []
        for nm, cap, flex, note in self.items:
            rows.append([nm, f'{cap:.1f}' if cap else "—", f'{flex:.1f}',
                         f'{flex/cap*100:.0f}%' if cap else "—", note])
        rows.append(["合计", "—", f'{self.flex_sum:.1f}', "—", f'按可实现率 {self.real*100:.0f}% 折算 {self.cut:.1f}MW'])
        return rows
