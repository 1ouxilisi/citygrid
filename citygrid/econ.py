# -*- coding: utf-8 -*-
"""经济性与财务评价

按增量配电网模式建模：收入来自售电价差，成本含运维、折旧、税。
指标：回收期、IRR、NPV、LCC、度电投资成本。附敏感性分析。
"""
import math


def npv(rate, cfs):
    return sum(cf / (1 + rate) ** i for i, cf in enumerate(cfs))


def irr(cfs, lo=-0.5, hi=1.0):
    """二分法求内部收益率"""
    for _ in range(200):
        mid = (lo + hi) / 2
        v = npv(mid, cfs)
        if abs(v) < 1e-6:
            return mid
        if v > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


class Econ:
    def __init__(self, city, green, price_buy=0.42, price_sell=0.60,
                 om_rate=0.015, life=25, tax=0.25, salvage=0.05, disc=0.06):
        self.city = city
        self.green = green
        self.pb = price_buy          # 购电价 元/kWh
        self.ps = price_sell         # 售电价 元/kWh
        self.om_rate = om_rate
        self.life = life
        self.tax = tax
        self.salvage = salvage
        self.disc = disc
        self._run()

    def _run(self):
        c = self.city
        self.inv = c.inv                                   # 万元
        self.energy = self.green.demand * 1e4              # 万 kWh/年
        self.spread = self.ps - self.pb
        self.rev = self.energy * self.spread                # 万元/年
        self.om = self.inv * self.om_rate
        self.dep = self.inv * (1 - self.salvage) / self.life
        self.ebt = self.rev - self.om - self.dep
        self.taxv = max(0.0, self.ebt * self.tax)
        self.net = self.ebt - self.taxv
        self.cf = self.net + self.dep                      # 年经营现金流
        # 现金流序列（第 0 年投资为负）
        self.cfs = [-self.inv] + [self.cf] * self.life
        last = self.cfs[-1] + self.inv * self.salvage
        self.cfs[-1] = last
        # 指标
        self.payback = self.inv / self.cf
        self.irr = irr(self.cfs)
        self.npv = npv(self.disc, self.cfs)
        # LCC
        ann = sum(1 / (1 + self.disc) ** i for i in range(1, self.life + 1))
        self.pv_om = self.om * ann
        self.lcc = self.inv + self.pv_om - self.inv * self.salvage / (1 + self.disc) ** self.life
        self.unit_cost = self.lcc / (self.energy * self.life)   # 元/kWh
        # 累计现金流
        self.cum = []
        acc = -self.inv
        for i in range(1, self.life + 1):
            acc += self.cfs[i]
            self.cum.append(acc)

    def sensitivity(self):
        """±10% 扰动对 IRR 的影响"""
        out = []
        base = self.irr
        for nm, fn in [("投资 +10%", lambda s: self._clone(inv_k=1.1)),
                       ("售电价 −10%", lambda s: self._clone(ps_k=0.9)),
                       ("售电量 −10%", lambda s: self._clone(energy_k=0.9)),
                       ("运维费 +20%", lambda s: self._clone(om_k=1.2))]:
            r = fn(None)
            out.append([nm, f'{(r.irr-base)*100:+.2f}', f'{r.irr*100:.2f}%'])
        return out

    def _clone(self, inv_k=1.0, ps_k=1.0, energy_k=1.0, om_k=1.0):
        e = Econ.__new__(Econ)
        e.__dict__.update(self.__dict__)
        e.inv = self.inv * inv_k
        e.energy = self.energy * energy_k
        e.ps = self.pb + self.spread * ps_k
        e.om = self.inv * self.om_rate * om_k
        e.dep = e.inv * (1 - e.salvage) / e.life
        e.rev = e.energy * (e.ps - e.pb)
        e.ebt = e.rev - e.om - e.dep
        e.taxv = max(0.0, e.ebt * e.tax)
        e.net = e.ebt - e.taxv
        e.cf = e.net + e.dep
        e.cfs = [-e.inv] + [e.cf] * e.life
        e.cfs[-1] += e.inv * e.salvage
        e.payback = e.inv / e.cf
        e.irr = irr(e.cfs)
        e.npv = npv(e.disc, e.cfs)
        return e
