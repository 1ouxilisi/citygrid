# -*- coding: utf-8 -*-
"""新能源接入与碳排放核算

分布式光伏可开发量按屋顶资源法估算：
    装机 = 建设用地 × 建筑密度 × 屋顶可用率 × 单位面积容量 × 开发率
储能按光伏装机的一定比例、2 小时时长配置。
碳排放按基准线排放因子法核算。
"""
import math

# 基准线排放因子（tCO2/MWh），全国电网平均
EF_BASE = 0.581
# 分布式光伏全生命周期排放（tCO2/MWh）
EF_PV = 0.041


class Green:
    def __init__(self, city, build_ratio=0.60, build_density=0.35,
                 roof_usable=0.40, kw_per_m2=0.15, dev_rate=0.30,
                 hours=1300, storage_ratio=0.15, storage_h=2.0,
                 green_trade=0.10):
        self.city = city
        self.build_ratio = build_ratio      # 建设用地占规划面积
        self.build_density = build_density  # 建筑密度
        self.roof_usable = roof_usable      # 屋顶可用率
        self.kw_per_m2 = kw_per_m2          # 单位面积装机
        self.dev_rate = dev_rate            # 实际开发率
        self.hours = hours                  # 年等效利用小时
        self.storage_ratio = storage_ratio
        self.storage_h = storage_h
        self.green_trade = green_trade
        self._run()

    def _run(self):
        c = self.city
        area_m2 = c.c["area_km2"] * 1e6
        self.build_area = area_m2 * self.build_ratio            # m²
        self.roof_area = self.build_area * self.build_density * self.roof_usable
        self.pv_theory = self.roof_area * self.kw_per_m2 / 1000  # MWp
        self.pv_cap = self.pv_theory * self.dev_rate             # MWp
        # 年发电量（亿 kWh）
        self.pv_gen = self.pv_cap * self.hours / 1e5
        # 全社会用电量
        self.demand = c.load * 5600 / 1e5                        # 亿 kWh
        self.pen = self.pv_gen / self.demand
        # 储能
        self.st_p = self.pv_cap * self.storage_ratio
        self.st_e = self.st_p * self.storage_h
        # 碳
        self.co2_base = self.demand * 10 * EF_BASE               # 万吨
        self.co2_pv = self.pv_gen * 10 * (EF_BASE - EF_PV)
        self.co2_trade = self.demand * self.green_trade * 10 * EF_BASE
        self.co2_cut = self.co2_pv + self.co2_trade
        self.cut_rate = self.co2_cut / self.co2_base
        self._impact()

    def _impact(self):
        """对电网的影响校核"""
        c = self.city
        # 午间净负荷（光伏出力按 0.8 倍装机）
        self.pv_noon = self.pv_cap * 0.8
        self.load_noon = c.load * 0.85
        self.net_noon = self.load_noon - self.pv_noon
        # 节假日轻负荷（0.4 倍）时的反送
        self.load_min = c.load * 0.40
        self.reverse = max(0.0, self.pv_noon - self.load_min)
        # 分布式逆变器短路贡献（按 1.2 倍额定，分散接入 10kV）
        self.ik_add = self.pv_cap * 1.2 / (c.n110 * 2 * c.t110["mva"] / 10) * 0
        # 电压抬升估算：按线路阻抗与注入功率粗算（%）
        self.dv = self.pv_cap / c.n10 * 0.35                    # 每回馈线注入（MW）× 0.35%/MW
        self.checks = [
            ["午间净负荷", f'{self.net_noon:.1f} MW', self.net_noon > 0,
             "不反送" if self.net_noon > 0 else "存在反送"],
            ["节假日最小负荷反送", f'{self.reverse:.1f} MW', self.reverse <= c.load * 0.15,
             "储能可吸收" if self.reverse <= c.load * 0.15 else "需限制出力"],
            ["10kV 母线电压抬升", f'{self.dv:.2f} %', self.dv <= 7.0,
             "合格" if self.dv <= 7.0 else "超限，需调压"],
            ["光伏渗透率", f'{self.pen*100:.1f} %', self.pen <= 0.30,
             "可全额消纳" if self.pen <= 0.30 else "需配储或外送"],
            ["储能配置", f'{self.st_p:.0f} MW / {self.st_e:.0f} MWh', True, "2h 时长"],
        ]
