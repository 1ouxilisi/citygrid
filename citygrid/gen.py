# -*- coding: utf-8 -*-
"""城市电网参数化生成器：输入城市参数，输出指标报告 + 地理接线 + 主接线。"""
import json, math, os
from .drawlib import Sheet


SCOPE_PRESET = {
    # 城区/新区：本次 4 个算例的原始口径，mw_per_110 经海盐样本校准
    "urban": {"mw_per_110": 48.3, "den_min": 3.0, "den_max": 15.0,
              "rad_max": 3.0, "st_share_max": 1.2,
              "t110_mva": 50, "t110_nper": 2,
              "r220_min2": 1.7, "r220_min3": 1.9, "r110_min": 1.9,
              "st_cost_wan": 17000},
    # 县域：8 样本实测每站供荷 32.5~35.2，取中位 34；单站容量按 2×31.5
    "county": {"mw_per_110": 34.0, "den_min": 0.1, "den_max": 1.5,
               "rad_max": 15.0, "st_share_max": 2.0,
               "t110_mva": 31.5, "t110_nper": 2,
               "r220_min2": 1.0, "r220_min3": 1.0, "r110_min": 1.9,
               "st_cost_wan": 15000},
    # 中心城区：有 35kV 层分流、220kV 直供 10kV，110kV 每站供荷显著偏高
    "metro": {"mw_per_110": 85.0, "den_min": 5.0, "den_max": 28.0,
              "rad_max": 3.0, "st_share_max": 1.2,
              "t110_mva": 50, "t110_nper": 2, "r220_target": 1.55,
              "r220_min2": 1.5, "r220_min3": 1.5, "r110_min": 1.15,
              "st_cost_wan": 45000,
              # 老中心城区（上海型）带 35kV 中间层：110kV 只做高压配电，负荷经 35kV 分包
              "sub35": False, "mw_per_35": 45.0, "mw_per_110_35": 75.3,
              "t35_mva": 31.5, "t35_nper": 2,
              # 带 35kV 层的老中心城区：220kV 同时供 110kV 与 35kV，站多容量小，容载比实测 2.77
              "r220_target_sub35": 2.77},
}


class City:
    def __init__(self, cfg):
        self.c = cfg
        self.name = cfg["name"]
        self.ds = cfg["districts"]
        self.sim = cfg.get("simultaneity", 0.85)
        self.sk = cfg.get("system_fault_mva", 8000)
        self.line = cfg.get("line_km_220", 28)
        self.t500 = cfg.get("transformer_500")
        self.sk500 = cfg.get("system_fault_mva_500", 40000)
        self.t220 = cfg.get("transformer_220", {"mva": 180, "uk_hm": .14, "uk_hl": .36})
        self.scope = cfg.get("scope", "urban")
        _ps = SCOPE_PRESET.get(self.scope, SCOPE_PRESET["urban"])
        self.sub35 = bool(cfg.get("sub35", _ps.get("sub35", False)))
        self.den_min, self.den_max = _ps["den_min"], _ps["den_max"]
        self.rad_max = _ps["rad_max"]
        self.st_share_max = _ps["st_share_max"]
        _rdef = _ps.get("r220_target_sub35" if self.sub35 else "r220_target", 1.85)
        self.r220_target = cfg.get("r220_target", _rdef)
        self.r220_min2 = _ps.get("r220_min2", 1.7)
        # 上限：带 35kV 层的老中心城区 220kV 站多容量小，实测容载比 2.77，上限放到 3.0
        self.r220_max2 = cfg.get("r220_max2", 3.0 if self.sub35 else 2.0)
        self.r220_max3 = cfg.get("r220_max3", 3.0 if self.sub35 else 2.1)
        self.st_unit_max = cfg.get("st_unit_max", 85.0 if self.sub35 else 63.0)
        self.r220_min3 = _ps.get("r220_min3", 1.9)
        self.r110_min = _ps.get("r110_min", 1.9)
        self.t110 = cfg.get("transformer_110",
                            {"mva": _ps["t110_mva"], "uk": .105,
                             "n_per": _ps["t110_nper"]})
        self.cost = cfg.get("unit_cost_yuan_kw", 9073)
        self.st_cost = cfg.get("station_cost_wan",
                               SCOPE_PRESET.get(self.scope, {}).get("st_cost_wan", 17000))
        # 110kV/35kV 站本体造价（万元/座），户内站按 1.4 倍系数
        _in = 1.4 if self.sub35 else 1.0
        self.st_cost_110 = cfg.get("station_cost_110_wan", 8000 * _in)
        # 110kV 主变按容量计价：20 万元/MVA（50MVA ≈ 1000 万/台，与核准样本吻合）
        # 220kV 主变增容与增加间隔（默认关闭，置 0 时历史口径不变）
        self.tr220_per_mva = cfg.get("transformer_220_wan_per_mva", 0.0)
        self.tr220_base_mva = cfg.get("transformer_220_base_mva", 360.0)  # 站本体含 2×180MVA
        self.tr220_bay = cfg.get("transformer_220_bay_wan", 0.0)
        self.tr110_per_mva = cfg.get("transformer_110_wan_per_mva", 20.0)
        self.tr110_base_mva = cfg.get("transformer_110_base_mva", 100.0)  # 站本体含 2×50MVA
        self.st_cost_35 = cfg.get("station_cost_35_wan", 4500 * _in)
        self.n_per_station = self.t220.get("n_per", 2)
        # 110kV 站型独立于 220kV：高密度城区常配 3×50MVA 以提高主变 N-1 能力
        self.n_per110 = self.t110.get("n_per", 2)
        self.mw_per_35 = cfg.get("mw_per_35", _ps.get("mw_per_35", 45.0))
        self.mw_per_110_35 = cfg.get("mw_per_110_35", _ps.get("mw_per_110_35", 75.3))
        self.t35 = cfg.get("transformer_35", {"mva": _ps.get("t35_mva", 31.5),
                                              "n_per": _ps.get("t35_nper", 2)})

    def compute(self):
        self.gross = sum(d["area_km2"] * d["density"] for d in self.ds)
        self.load = self.gross * self.sim
        self.den = self.load / self.c["area_km2"]
        # 网供负荷：容载比的分母按规范应取网供最大负荷（含网损），而非用户侧负荷。
        # p_loss=0 时与旧行为完全一致（向后兼容）；填 0.058 即按 5.8% 综合线损折算。
        self.p_loss = float(self.c.get("p_loss", 0.0))
        self.load_grid = self.load / (1.0 - self.p_loss) if self.p_loss else self.load
        # 220kV 站是否直供 10kV 出线（DL/T 599-2016 5.7b：有出线≤20kA，无出线≤25kA）
        self.mv_out_220 = bool(self.c.get("mv_out_220", False))
        self.k10_allow = 20.0 if self.mv_out_220 else 25.0
        # 配电设备容量（DL/T 5729-2016 8.5.2 / 8.5.3）
        self.room_kva = self.c.get("room_kva", 800)
        self.box_kva = self.c.get("box_kva", 630)
        # 500kV 站：上级电源，按 N-1 单台带载配置
        if self.t500:
            mva5 = self.t500["mva"]
            np5 = self.t500.get("n_per", 2)
            # 500kV 属输电网，N-1 允许短时过载与切负荷，按目标容载比 1.55 配置，不按严格 N-1
            self.n500 = max(2, math.ceil(self.load * 1.55 / (np5 * mva5)))
            self.cap500 = self.n500 * np5 * mva5
            self.r500 = self.cap500 / self.load
        else:
            self.n500, self.cap500, self.r500 = 0, 0, 0

        # 220kV 站：每站 2×180MVA，N-1 后单台带载，负载率按 100%
        cap1 = self.t220["mva"]
        np_ = self.n_per_station
        # 站数取 N-1 下限与容载比下限的较大者：小城市由 N-1 控制，大城市由容载比控制
        if np_ <= 1:
            # 单台主变站：不具备 N-1 能力，只能按容载比配置，并单独告警
            self.n220 = max(2, math.ceil(self.load * self.r220_target / (np_ * cap1)))
            self.n1_ok = False
        else:
            self.n220 = max(2,
                            math.ceil(self.load / ((np_ - 1) * cap1)),
                            math.ceil(self.load * self.r220_target / (np_ * cap1)))
            self.n1_ok = True
        # 混合站型：中心城区实际是 180/240/300MVA 单台、2~3 台混编，单一站型拟合不出实测均值
        self.t220_mix = None
        _mix = self.c.get("transformer_220_mix")      # 显式配比 {"720": 3, "600": 11}
        _types = self.c.get("t220_mix_types")          # 候选单站容量，如 [600, 720]
        if _mix:
            self.t220_mix = {float(k): int(v) for k, v in _mix.items()}
            self.n220 = sum(self.t220_mix.values())
            self.cap220 = sum(k * v for k, v in self.t220_mix.items())
        elif _types:
            _t = float(self.load * self.r220_target)
            _ts = sorted([float(x) for x in _types])
            _best = None
            for _n in range(max(2, math.ceil(_t / _ts[-1]) - 1),
                            math.ceil(_t / _ts[0]) + 2):
                for _k in range(_n + 1):           # _k 座大站，其余小站
                    _cap = _k * _ts[-1] + (_n - _k) * _ts[0]
                    _err = abs(_cap - _t)
                    if _best is None or _err < _best[0] - 1e-9 or \
                       (abs(_err - _best[0]) < 1e-9 and _n < _best[1]):
                        _best = (_err, _n, _k, _cap)
            _, _n, _k, _cap = _best
            self.n220 = _n
            self.cap220 = _cap
            self.t220_mix = {_ts[-1]: _k, _ts[0]: _n - _k} if _k else {_ts[0]: _n}
        else:
            self.cap220 = self.n220 * np_ * cap1
        # 每站容量与实际台数：mix 站型下各站不同，N-1 校核必须按实际取，不能用均值
        if self.t220_mix:
            self.station_caps = [float(k) for k, v in self.t220_mix.items()
                                 for _ in range(int(v))]
        else:
            self.station_caps = [float(np_ * cap1)] * int(self.n220)
        self.cap_station_max = max(self.station_caps)
        self.units_max_station = self.cap_station_max / cap1
        # 站级 N-1 备用率：掉最大一座站后剩余容量 / 全网负荷（MVA，PF 取 0.95）
        self.r220_n1s = (self.cap220 - self.cap_station_max) / (self.load / 0.95)
        self.r220 = self.cap220 / self.load_grid
        # 110kV 承荷比例：220kV 站若直供 10kV，110kV 只承担 85%；否则承担全部
        # 2.38.0 起支持显式配置 share_110（用于特大城市 220kV 直降 35kV 的场景）
        self.share110 = self.c.get("share_110", 0.85 if self.mv_out_220 else 1.0)
        self.load110 = self.load * self.share110
        # 每站供荷 MW：46 为保守值，经海盐实例校准上修至 48.3（N-1 单台带载约 97%）
        if self.sub35:
            # 35kV 中间层：110kV 站只做高压配电，每站供荷按有 35kV 分流的实测值
            self.mw_per110 = self.c.get("mw_per_110", self.mw_per_110_35)
        else:
            self.mw_per110 = self.c.get("mw_per_110", SCOPE_PRESET[self.scope]["mw_per_110"])
        self.n110 = max(2, math.ceil(self.load110 / self.mw_per110))
        self.cap110 = self.n110 * self.t110.get("n_per", 2) * self.t110["mva"]
        # 已建（本期）110kV 站数：新建区按本期建，存量城区按现状座数
        self.n110_built = self.c.get("n110_built", self.n110)
        # 容载比按网供负荷核算（规范口径），站数按用户侧负荷选（已含 r_target 裕度）
        self.r110 = self.cap110 / (self.load110 / (1.0 - self.p_loss) if self.p_loss else self.load110)
        # 110kV 站级 N-1：掉一座站后剩余容量 / 110kV 层负荷（MVA，PF 取 0.95）
        self.station_cap110 = self.t110.get("n_per", 2) * self.t110["mva"]
        self.r110_n1s = (self.cap110 - self.station_cap110) / (self.load110 / 0.95)
        # 35kV 层（仅在 sub35 时存在）：承接 110kV 以下的全部负荷
        if self.sub35:
            self.n35 = max(2, math.ceil(self.load110 / self.mw_per_35))
            self.cap35 = self.n35 * self.t35["n_per"] * self.t35["mva"]
            self.r35 = self.cap35 / self.load110
            self.r_hv = (self.cap110 + self.cap35) / self.load110   # 高压配网综合容载比
        else:
            self.n35 = 0
            self.cap35 = 0.0
            self.r35 = None
            self.r_hv = self.r110
        # 10kV 出线
        # 2.38.0：单回 10kV 带负荷可配（新城 3.81MW，上海城区电缆取 6.0MW）
        self.per_feeder_mw = float(self.c.get("per_feeder_mw", 3.81))
        self.n10 = math.ceil(self.load / self.per_feeder_mw)
        # 短路电流（标幺，S_B=100MVA）
        Xs = 100.0 / self.sk
        XL = 0.4 * self.line / 529.0
        XT = self.t220["uk_hm"] * 100 / self.t220["mva"]
        XTHL = self.t220["uk_hl"] * 100 / self.t220["mva"]
        # 并联台数：短路电流按实际并联台数折算（同容量下台数越多，等值阻抗越小、短路越大；
        # 同台数下单台容量越大，阻抗越小、短路越大）
        _np220 = max(1, self.n_per_station)
        _np110 = max(1, getattr(self, "n_per110", 2))
        _np35 = max(1, self.t35.get("n_per", 2)) if self.sub35 else 1
        self.ik500 = 0.0011 * self.sk500          # 500kV 母线三相短路（基准 525kV）
        self.ik220 = 251 / Xs / 1000
        self.ik110 = 502 / (Xs + XL / 2 + XT / _np220) / 1000
        # 县域：220kV 站不直供 10kV，10kV 短路由 110kV 主变阻抗决定
        if self.scope == "county":
            _XT110 = self.t110["uk"] * 100 / self.t110["mva"]
            self.ik10s = 5499 / (Xs + XL / 2 + _XT110) / 1000
            self.ik10p = 5499 / (Xs + XL / 2 + _XT110 / _np110) / 1000
        elif self.sub35:
            # 带 35kV 层：10kV 电源来自 35kV 主变，短路由 110kV 母线阻抗 + 110kV 变压器 + 35kV 主变串联决定
            _XT110 = self.t110["uk"] * 100 / self.t110["mva"]
            _XT35 = 0.105 * 100 / self.t35["mva"]
            # 分列运行：每段 10kV 母线由单台 110kV 主变经单台 35kV 主变供电，阻抗不并
            self.ik10s = 5499 / (Xs + XL / 2 + XT / _np220 + _XT110 + _XT35) / 1000
            self.ik10p = 5499 / (Xs + XL / 2 + XT / _np220 + _XT110 / _np110
                                 + _XT35 / _np35) / 1000
        else:
            self.ik10s = 5499 / (Xs + XL / 2 + XTHL) / 1000
            self.ik10p = 5499 / (Xs + XL / 2 + XTHL / _np220) / 1000
        # 110kV 站第 3 台主变属增容，超出"每站 2 台含在站本体"的默认口径，单列计列
        # 每站主变总容量超出基准（2×50MVA）的部分，按 20 万元/MVA 单列
        _np110 = getattr(self, "n_per110", 2)
        _cap_tr = _np110 * self.t110["mva"]
        self.extra_tr110 = self.n110 * max(0.0, _cap_tr - self.tr110_base_mva) * self.tr110_per_mva
        _cap220 = self.n_per_station * self.t220["mva"]
        self.extra_tr220 = self.n220 * (max(0.0, _cap220 - self.tr220_base_mva) * self.tr220_per_mva
                                        + max(0, self.n_per_station - 2) * self.tr220_bay)
        self.inv = (self.load * 1000 * self.cost / 1e4
                    + self.extra_tr110 + self.extra_tr220)  # 万元
        # 线网+配网按单位指标单列时，站本体改用实算值——否则"加一座站"在总投资上看不出增量
        _cn = self.c.get("unit_cost_line_yuan_kw")
        self.radius10 = math.sqrt(self.c["area_km2"] / self.n110 / math.pi)
        # 增容后实际单位投资（元/kW），R09 与总说明均按此口径
        self.unit_inv = self.inv * 1e4 / (self.load * 1000)
        self.st_220 = self.n220 * self.st_cost + self.extra_tr220
        self.st_110 = (self.n110 * self.st_cost_110 + self.extra_tr110)
        self.st_35 = getattr(self, "n35", 0) * self.st_cost_35
        self.st_all = self.st_220 + self.st_110 + self.st_35
        if _cn is not None:
            # 220kV 进出线按站单列（每座 5,000 万），其余线路与配网按单位指标
            _line220 = float(self.c.get("line_cost_220_wan", 5000))
            self.inv = (self.st_all + self.n220 * _line220
                        + self.load * 1000 * _cn / 1e4)
            self.unit_inv = self.inv * 1e4 / (self.load * 1000)
        self.st_ratio = self.st_all / self.inv * 100      # 站本体占静态投资比例
        self.other_inv = self.inv - self.st_all           # 线路 + 配网 + 其他
        self.st_total = self.st_220
        self.st_unit = self.st_total / (self.n220 * self.n_per_station * self.t220["mva"])
        self.st_share = self.n_per_station * self.t220["mva"] / self.load
        # 校验
        self.warn = []
        if not getattr(self, "n1_ok", True):
            self.warn.append("220kV 站为单台主变配置，不具备 N-1 能力（县域常见，须在设计说明中披露）")
        if self.t500 and not (1.5 <= self.r500 <= 1.8):
            self.warn.append(f"500kV 容载比 {self.r500:.2f} 超出 1.5~1.8（GB/T 50293 表 6.2.5）")
        _r_lo = 1.5 if self.scope == "metro" else 1.7
        if not (_r_lo <= self.r220 <= 2.0) and self.scope != "county":
            self.warn.append(f"220kV 容载比 {self.r220:.2f} 超出 1.7~2.0（GB/T 50293 表 6.2.5）")
        if not (1.9 <= self.r110 <= 2.1):
            self.warn.append(f"110kV 容载比 {self.r110:.2f} 超出 1.9~2.1")
        if self.ik10s > self.k10_allow:
            self.warn.append(f"10kV 分列短路 {self.ik10s:.1f}kA 超 {self.k10_allow:.0f}kA（"
                             f"{'220kV 站出线' if self.mv_out_220 else '220kV 站无出线'}口径）")
        if self.ik10p > 20:
            self.warn.append(f"10kV 并列短路电流 {self.ik10p:.1f}kA 超 20kA，须保持分列运行")
        if self.ik110 > 31.5:
            self.warn.append(f"110kV 短路电流 {self.ik110:.1f}kA 超 31.5kA")
        # 配网层（1.9.1）：挂到属性上，供 rules.json 直接校验
        self.dist_layer()
        return self

    def dist_layer(self):
        """把 dist() 的关键结果平铺为属性，便于规则引擎按 key 取值。"""
        from .dist import MVA_PER_FEEDER, PF1
        d = self.dist()
        self.d = d
        self.feeder_n = d["feeder_n"]
        self.feeder_mw = d["feeder_mw"]
        # 单回负载率按线路额定 7.3MVA（400A 电缆）× 功率因数折算
        self.feeder_rate = d["feeder_mw"] / (7.3 * PF1)
        self.mvar_cfg = d["reactive_mvar"]
        self.ic_a = d["ic_a"]
        self.ground_mode = d["grounding"]["mode"]
        self.open_n = d["open_n"]
        self.ring_n = d["ring_n"]
        self.open_per_feeder = d["feeder_n"] / d["open_n"]
        self.term_total = d["terminals"]["total"]
        # 2.1.0：馈线组与环网/放射回数（网格图要用）
        self.group_n = d["group_n"]
        self.feeder_per_group = d["feeder_per_group"]
        self.ring_feeder_n = d["ring_feeder_n"]
        self.radial_feeder_n = d["radial_feeder_n"]
        return d

    def dist(self, **kw):
        """配网层配置（10kV）：出线回数、无功、电容电流、接地方式、终端套数。

        1.9.0 新增。返回 dict，键见 dist.plan()。默认系数按 60km²/319MW 标定，
        其他规模可通过 kw 覆盖（mva_per / pf / cable_ratio / mw_per_xfmr 等）。
        """
        from .dist import plan
        return plan(self.load, self.c["area_km2"], **kw)

    def dist_figure(self, path):
        """直接出 10kV 配电网网格划分图（A1 单页 PDF）。2.0.0 新增。

        改示例 json 的负荷或面积重跑即可得新图，无需重画。
        """
        from .distfig import draw
        return draw(self, path)

    def rows(self):
        return [[d["name"], f'{d["area_km2"]:.0f}', f'{d["density"]:.2f}',
                 f'{d["area_km2"]*d["density"]:.1f}', f'{d["area_km2"]*d["density"]*self.sim:.1f}']
                for d in self.ds]


def T(s, x, y, txt, h=1.8, al="center", va="center", c=7):
    s.text(x, y, txt, h=(h if h >= 1.6 else 1.6), align=al, valign=va, color=c)


def draw_geo(c, path):
    """地理接线图（1.0.0：坐标由 geo.layout 自动生成，支持任意站数）"""
    from .geo import layout
    W, H = 594, 420
    s = Sheet(W, H, scale=1.0, name="地理接线", no="G-01")
    s.add_frame(project=c.name + "城市电网（参数化生成）",
                subtitle="220kV / 110kV 电网地理接线图", designed="张鸿鑫",
                drawn="张鸿鑫", checked="—", date="2026-12-04",
                drawing_no="G-01", scale_text="示意", stage="规划阶段",
                rev_no="B", rev_date="2026-12-04", rev_desc="按实际站数重排")
    T(s, 40, 398, "城市电网地理接线图", 4.0, "left", c=1)
    T(s, 40, 386, f'{c.c["width_km"]}km × {c.c["height_km"]}km  {c.c["area_km2"]}km²   '
                  f'最大负荷 {c.load:.0f}MW   负荷密度 {c.den:.2f}MW/km²   '
                  f'500kV {c.n500} 座 / 220kV {c.n220} 座 / 110kV {c.n110} 座',
      1.7, "left", c=8)

    L = layout(c)
    aw, ah = L["W"], L["H"]
    sc = min(388.0 / aw, 246.0 / ah)
    gw, gh = aw * sc, ah * sc
    X0 = 56 + (388 - gw) / 2
    Y0 = 106
    fx = lambda x: X0 + x * sc
    fy = lambda y: Y0 + y * sc

    # 分区底图
    for b in L["bands"]:
        s.rect(fx(b["x0"]), fy(0), (b["x1"] - b["x0"]) * sc, gh,
               lw=0.4, color=5, fill=255)
        s.text(fx((b["x0"] + b["x1"]) / 2), fy(0) - 9, b["name"],
               h=1.6, align="center", color=5)
        s.text(fx((b["x0"] + b["x1"]) / 2), fy(0) - 15,
               f'{b["load"]:.0f} MW', h=1.7, align="center", color=1)
    s.rect(fx(0), fy(0), gw, gh, lw=0.9, color=5)

    n22, n11 = len(L["s220"]), len(L["s110"])
    sz220 = 12 if n22 <= 8 else (8 if n22 <= 20 else 6)
    sz110 = 7 if n11 <= 20 else (5 if n11 <= 60 else 3.6)
    s220 = [(fx(p["x"]), fy(p["y"])) for p in L["s220"]]
    s110 = [(fx(p["x"]), fy(p["y"])) for p in L["s110"]]

    def _trim(ax, ay, bx, by, ra, rb):
        """把线段两端各缩进站框半径，避免线穿进站符号内部"""
        d = math.hypot(bx - ax, by - ay) or 1.0
        ux, uy = (bx - ax) / d, (by - ay) / d
        return (ax + ux * ra, ay + uy * ra, bx - ux * rb, by - uy * rb)

    for k, hi in L["links110"]:
        ax, ay = s220[hi]
        bx, by = s110[k]
        x1, y1, x2, y2 = _trim(ax, ay, bx, by, sz220 * 0.62, sz110 * 0.72)
        s.line(x1, y1, x2, y2, lw=0.32, color=8)

    for a, b, kind in L["links220"]:
        ax, ay = s220[a]
        bx, by = s220[b]
        if kind == "tie":
            x1, y1, x2, y2 = _trim(ax, ay, bx, by, sz220 * 0.6, sz220 * 0.6)
            s.line(x1, y1, x2, y2, lw=0.55, color=8, dash="dash")
        else:
            x1, y1, x2, y2 = _trim(ax, ay, bx, by, sz220 * 0.58, sz220 * 0.58)
            s.line(x1, y1, x2, y2, lw=1.15, color=1)

    if c.n500 >= 1:
        step = aw / (c.n500 + 1)
        for i in range(c.n500):
            sx = fx(step * (i + 1))
            sy = fy(ah) + 18
            s.circle(sx, sy, 3.5, lw=0.6, color=1, fill=252)
            s.text(sx, sy + 7, f"500kV-{i+1}", h=1.2, align="center", color=1)
            near = min(range(n22), key=lambda k: abs(s220[k][0] - sx))
            s.line(sx, sy - 3.5, s220[near][0], s220[near][1] + sz220 / 2,
                   lw=0.8, color=1, dash="dot")

    for i, (x, y) in enumerate(s220):
        s.rect(x - sz220 / 2, y - sz220 / 2, sz220, sz220,
               lw=0.7, color=1, fill=252)
        if n22 <= 30:
            s.text(x + sz220 / 2 + 1.2, y + sz220 / 2 - 0.5, f"A{i+1}",
                   h=1.45, align="left", color=1)
    for i, (x, y) in enumerate(s110):
        s.rect(x - sz110 / 2, y - sz110 / 2, sz110, sz110,
               lw=0.4, color=5, fill=255)
        if n11 <= 24:
            s.text(x, y + sz110 / 2 + 3, f"S{i+1}", h=1.1, align="center", color=5)

    # 图例（右上）
    lx, ly = 454, 330
    s.rect(lx, ly - 56, 96, 62, lw=0.4, color=7, fill=255)
    s.text(lx + 48, ly - 2, "图  例", h=1.6, align="center", color=1)
    s.rect(lx + 6, ly - 13, 10, 8, lw=0.7, color=1, fill=252)
    s.text(lx + 22, ly - 10, "220kV 变电站", h=1.3, align="left", color=1)
    s.rect(lx + 6, ly - 25, 7, 6, lw=0.4, color=5, fill=255)
    s.text(lx + 22, ly - 23, "110kV 变电站", h=1.3, align="left", color=5)
    s.line(lx + 6, ly - 34, lx + 18, ly - 34, lw=1.0, color=1)
    s.text(lx + 22, ly - 34, "220kV 线路", h=1.3, align="left", color=1)
    if c.n500 >= 1:
        s.line(lx + 6, ly - 43, lx + 18, ly - 43, lw=0.8, color=1, dash="dot")
        s.text(lx + 22, ly - 43, "500kV 进线", h=1.3, align="left", color=1)
    s.line(lx + 6, ly - 51, lx + 18, ly - 51, lw=0.3, color=8)
    s.text(lx + 22, ly - 51, "110kV 线路", h=1.3, align="left", color=5)

    # 容量指标（右中）
    kx, ky = 454, 246
    s.rect(kx, ky - 52, 96, 58, lw=0.4, color=7, fill=255)
    s.text(kx + 48, ky - 2, "电 网 规 模", h=1.6, align="center", color=1)
    rows = ([f'500kV  {c.n500}×2×1000  {c.cap500:.0f}MVA'] if c.n500 >= 1 else []) + [
            f'220kV  {c.n220}×{c.n_per_station}×{c.t220["mva"]:.0f}  {c.cap220:.0f}MVA',
            f'110kV  {c.n110}×{c.n_per110}×{c.t110["mva"] if hasattr(c, "t110") else 50:.0f}  {c.cap110:.0f}MVA',
            f'10kV   {c.n10} 回  半径 {c.radius10:.2f}km',
            f'短路   220/{c.ik220:.1f}  110/{c.ik110:.1f}',
            f'       10kV/{c.ik10s:.1f} kA',
            f'投资   {c.inv/10000:.1f} 亿元']
    for t, txt in enumerate(rows):
        s.text(kx + 6, ky - 11 - t * 6.2, txt, h=1.2, align="left", color=1)

    # 比例尺
    s.line(fx(0), fy(0) - 26, fx(0) + sc, fy(0) - 26, lw=1.2, color=1)
    s.line(fx(0), fy(0) - 23, fx(0), fy(0) - 29, lw=0.7, color=1)
    s.line(fx(0) + sc, fy(0) - 23, fx(0) + sc, fy(0) - 29, lw=0.7, color=1)
    s.text(fx(0) + sc / 2, fy(0) - 32, "1 km", h=1.3, align="center", color=1)

    s.to_pdf(path)

def draw_sld(c, path):
    """G-02 220kV 变电站电气主接线（2.41.0：10kV 出线按分段统计表达）"""
    import math as _m
    W, H = 594, 420
    s = Sheet(W, H, scale=1.0, name="主接线", no="G-02")
    s.add_frame(project=c.name + "城市电网（参数化生成）",
                subtitle=f'220kV 变电站电气主接线（{c.n220} 座典型）', designed="张鸿鑫",
                drawn="张鸿鑫", checked="—", date="2026-12-04",
                drawing_no="G-02", scale_text="示意", stage="规划阶段",
                rev_no="B", rev_date="2026-12-04", rev_desc="出线按段统计")
    T(s, 40, 398, "220kV 变电站电气主接线图", 3.4, "left", c=1)
    T(s, 40, 387, f'2×{c.t220["mva"]}MVA 三绕组  220/110/10kV   '
                  f'Uk 高-中 {c.t220["uk_hm"]*100:.0f}%  高-低 {c.t220["uk_hl"]*100:.0f}%   YNyn0d11',
      1.5, "left", c=8)

    B1, B2 = 334, 324
    s.line(80, B1, 512, B1, lw=1.5, color=1)
    s.line(80, B2, 512, B2, lw=1.5, color=1)
    T(s, 74, B1 + 3, "220kV Ⅰ", 1.4, al="right", c=1)
    T(s, 74, B2 + 3, "220kV Ⅱ", 1.4, al="right", c=1)

    for k, x in enumerate([125, 170, 428, 473]):
        s.line(x, 372, x, B1, lw=0.8, color=1)
        s.rect(x - 5, 344, 10, 9, lw=0.35, color=1, fill=15)
        s.line(x - 5, 353, x + 5, 344, lw=0.3, color=1)
        s.line(x + 1, B2 + 4, x + 1, B2 - 6, lw=0.3, color=1, dash="dot")
        T(s, x, 379, f'进线{k+1}', 1.35, c=1)
    T(s, 298, 368, "4 回 220kV（2 回引自 500kV 变 + 2 回站间联络）", 1.35, c=1)

    for i, x in enumerate([240, 350]):
        s.line(x, B2, x, 300, lw=0.9, color=1)
        s.circle(x, 288, 11, lw=0.6, color=1)
        s.circle(x - 14, 270, 10, lw=0.6, color=1)
        s.circle(x + 14, 270, 10, lw=0.6, color=1)
        s.line(x, 277, x - 9, 275, lw=0.4, color=1)
        s.line(x, 277, x + 9, 275, lw=0.4, color=1)
        T(s, x, 254, f'T{i+1}  2×{c.t220["mva"]}MVA', 1.4, c=1)
        s.line(x - 14, 260, x - 14, 212, lw=0.8, color=5)
        s.line(x + 14, 260, x + 14, 140, lw=0.8, color=3)

    # 110kV
    s.line(85, 212, 505, 212, lw=1.3, color=5)
    s.line(85, 204, 505, 204, lw=1.3, color=5)
    T(s, 79, 214, "110kV", 1.5, al="right", c=5)
    for k, x in enumerate([105, 130, 155, 180, 292, 317, 390, 415]):
        s.line(x, 204, x, 184, lw=0.5, color=5)
        s.rect(x - 3, 177, 6, 7, lw=0.3, color=5, fill=15)
        s.line(x, 177, x, 168, lw=0.5, color=5)
        T(s, x, 162, f'L{k+1}', 1.25, c=5)
    T(s, 300, 232, "8 回 110kV 出线  ·  内桥接线  ·  单母线分段 + BZT", 1.35, c=5)

    # 10kV：按每站实际回数分三段表达
    per_st = c.n10 / max(1.0, float(c.n220))
    n_int = int(round(per_st))
    s1 = int(_m.ceil(n_int / 3.0))
    s2 = int(_m.ceil((n_int - s1) / 2.0))
    sec = [s1, s2, n_int - s1 - s2]
    mwf = getattr(c, "per_feeder_mw", 3.81)
    Y10 = 140
    s.line(110, Y10, 488, Y10, lw=1.1, color=3)
    T(s, 104, Y10 + 2, "10kV", 1.5, al="right", c=3)
    for x in [244, 356]:
        s.rect(x - 4, Y10 + 1, 8, 7, lw=0.3, color=3, fill=15)
        T(s, x, Y10 + 12, "分段", 1.15, c=3)
    segs = [(116, 236), (252, 348), (364, 484)]
    for si, (x1, x2) in enumerate(segs):
        n = sec[si]
        for j in range(3):
            x = x1 + 14 + j * (x2 - x1 - 24) / 2.0
            s.line(x, Y10, x, Y10 - 10, lw=0.4, color=3)
            s.circle(x, Y10 - 13, 2.4, lw=0.3, color=3)
            s.line(x, Y10 - 16, x, Y10 - 21, lw=0.4, color=3)
        s.text((x1 + x2) / 2, Y10 - 27, f'{["Ⅰ","Ⅱ","Ⅲ"][si]} 段  {n} 回',
               h=1.45, align="center", color=3)

    # 左下：出线分组表
    tx, ty = 40, 92
    T(s, tx, ty + 8, "10kV 出线分组（本站）", 1.55, al="left", c=1)
    rows3 = [["分段", "出线", "环网组", "段负荷"],
             ["Ⅰ", f"{sec[0]} 回", f"{int(round(sec[0]*0.85/2))} 组", f"{sec[0]*mwf:.0f} MW"],
             ["Ⅱ", f"{sec[1]} 回", f"{int(round(sec[1]*0.85/2))} 组", f"{sec[1]*mwf:.0f} MW"],
             ["Ⅲ", f"{sec[2]} 回", f"{int(round(sec[2]*0.85/2))} 组", f"{sec[2]*mwf:.0f} MW"],
             ["合计", f"{n_int} 回", f"{int(round(n_int*0.85/2))} 组", f"{n_int*mwf:.0f} MW"]]
    cw3 = [26, 30, 28, 34]
    yy = ty
    for i, r in enumerate(rows3):
        yy -= 11.0
        xx = tx
        for j, cell in enumerate(r):
            s.rect(xx, yy, cw3[j], 11.0, lw=0.2, color=7)
            if i == 0 or i == 4:
                s.rect(xx, yy, cw3[j], 11.0, lw=0, fill=252)
            T(s, xx + cw3[j] / 2, yy + 5.5, cell, 1.4, al="center")
            xx += cw3[j]
    s.text(tx, yy - 5, f'全站 {n_int} 回、{n_int*mwf:.0f}MW（单回 {mwf:.1f}MW）；'
                        f'{c.n220} 座共 {c.n10} 回，环网率 85%，中性点经小电阻接地',
           h=1.2, align="left", color=8)
    if not getattr(c, "mv_out_220", True):
        s.text(tx, yy - 12, f'本方案 220kV 站不直供 10kV（mv_out_220=false）：本站 10kV 侧仅站用变，'
                            f'配网 {c.n10} 回由 {c.n110} 座 110kV 站承担（每站 '
                            f'{c.n10/max(1,c.n110):.0f} 回），见 G-06',
               h=1.2, align="left", color=1)

    # 右下：短路校验
    s.rect(180, 30, 180, 68, lw=0.4, color=7, fill=15)
    T(s, 190, 88, "短路电流校验", 1.5, al="left", c=1)
    T(s, 190, 76, f'220kV 母线  {c.ik220:.1f} kA  /  40 kA', 1.35, al="left", c=7)
    T(s, 190, 65, f'110kV 母线  {c.ik110:.1f} kA  /  31.5 kA', 1.35, al="left", c=7)
    T(s, 190, 54, f'10kV 分列   {c.ik10s:.1f} kA  /  {c.k10_allow:.0f} kA', 1.35, al="left", c=7)
    T(s, 190, 43, f'10kV 并列   {c.ik10p:.1f} kA  /  20 kA', 1.35, al="left", c=7)
    T(s, 190, 33, "10kV 须分列运行、母联闭锁", 1.25, al="left", c=1)


    s.to_png(path.replace(".pdf", ".png"), dpi=140)
    s.to_pdf(path)
    return path


def draw_sld110(c, path):
    """G-06 110kV 变电站电气主接线（2.41.0 新增：10kV 配网出线在这里落地）"""
    import math as _m
    W, H = 594, 420
    n110b = int(getattr(c, "n110_built", c.n110))
    nper = int(getattr(c, "n_per110", 3))
    mwf = getattr(c, "per_feeder_mw", 3.81)
    per_st = c.n10 / max(1, n110b)
    n_int = int(round(per_st))
    s1 = int(_m.ceil(n_int / float(nper)))
    rest = n_int - s1
    sec = [s1] + [int(_m.ceil(rest / float(nper - 1)))] * (nper - 1)
    while sum(sec) > n_int:
        sec[-1] -= 1
    while sum(sec) < n_int:
        sec[-1] += 1

    s = Sheet(W, H, scale=1.0, name="110kV主接线", no="G-06")
    s.add_frame(project=c.name + "城市电网（参数化生成）",
                subtitle="110kV 变电站电气主接线（含 10kV 配网出线）", designed="张鸿鑫",
                drawn="张鸿鑫", checked="—", date="2026-12-04",
                drawing_no="G-06", scale_text="示意", stage="规划阶段",
                rev_no="A", rev_date="2026-12-04", rev_desc="新增")
    T(s, 40, 398, "110kV 变电站电气主接线图", 3.4, "left", c=1)
    T(s, 40, 387, f'{nper}×{c.t110["mva"]:.0f}MVA 双绕组  110/10kV   '
                  f'Yn0d11   Uk {c.t110["uk"]*100:.1f}%', 1.5, "left", c=8)

    # 110kV：单母线分段 + 内桥
    BA, BB = 344, 336
    s.line(90, BA, 292, BA, lw=1.4, color=5)
    s.line(306, BA, 508, BA, lw=1.4, color=5)
    s.line(90, BB, 292, BB, lw=1.4, color=5)
    s.line(306, BB, 508, BB, lw=1.4, color=5)
    T(s, 84, BA + 3, "110kV Ⅰ", 1.4, al="right", c=5)
    T(s, 84, BB + 3, "110kV Ⅱ", 1.4, al="right", c=5)
    s.rect(294, BA - 6, 10, 12, lw=0.4, color=5, fill=15)
    T(s, 299, BA + 12, "母联", 1.2, c=5)
    for k, x in enumerate([130, 175, 425, 470]):
        s.line(x, 378, x, BA, lw=0.9, color=5)
        s.rect(x - 5, 352, 10, 9, lw=0.35, color=5, fill=15)
        s.line(x - 5, 361, x + 5, 352, lw=0.3, color=5)
        T(s, x, 384, f'进线{k+1}', 1.3, c=5)
    T(s, 299, 384, "4 回 110kV 进线（2 回电源 + 2 回站间联络）· 单母线分段", 1.3, c=5)

    # 主变 nper 台
    xs = [170 + i * (270.0 / max(1, nper - 1)) for i in range(nper)] if nper > 1 else [300]
    for i, x in enumerate(xs):
        s.line(x, BB, x, 313, lw=0.9, color=5)
        s.circle(x, 302, 11, lw=0.6, color=1)
        s.circle(x, 268, 11, lw=0.6, color=1)
        T(s, x, 246, f'T{i+1}  {c.t110["mva"]:.0f}MVA', 1.35, c=1)
        s.line(x, 256, x, 196, lw=0.85, color=3)

    # 10kV 三段母线
    Y10 = 196
    xs10 = [120, 300, 480]
    for i in range(nper):
        cx = xs10[i] if i < len(xs10) else xs10[-1]
        s.line(cx - 62, Y10, cx + 62, Y10, lw=1.2, color=3)

    # 段间联络（常开）
    for i in range(len(xs10) - 1):
        if xs10[i] + 62 < xs10[i + 1] - 62:
            s.line(xs10[i] + 62, Y10, xs10[i + 1] - 62, Y10, lw=0.4, color=3, dash="dash")

    # 出线
    for i in range(nper):
        cx = xs10[i] if i < len(xs10) else xs10[-1]
        n = sec[i] if i < len(sec) else sec[-1]
        for j in range(4):
            x = cx - 45 + j * 30
            s.line(x, Y10, x, Y10 - 10, lw=0.4, color=3)
            s.circle(x, Y10 - 13, 2.4, lw=0.3, color=3)
            s.line(x, Y10 - 16, x, Y10 - 22, lw=0.4, color=3)
        s.text(cx, Y10 - 31, f'{["Ⅰ","Ⅱ","Ⅲ","Ⅳ","Ⅴ"][i]} 段  {n} 回', h=1.45, align="center", color=3)

    T(s, 40, 218, f'10kV 出线 {n_int} 回/站 × {n110b} 座 = {n_int*n110b} 回'
                   f'（全市 {c.n10} 回）', 1.45, "left", c=3)

    # 表
    tx, ty = 40, 96
    T(s, tx, ty + 8, "10kV 出线分组（本站）", 1.55, al="left", c=1)
    rows = [["分段", "出线", "环网组", "段负荷", "主变负载率"]]
    for i in range(nper):
        n = sec[i] if i < len(sec) else sec[-1]
        rows.append([["Ⅰ", "Ⅱ", "Ⅲ", "Ⅳ", "Ⅴ"][i], f"{n} 回",
                     f"{int(round(n*0.85/2))} 组", f"{n*mwf:.0f} MW",
                     f"{n*mwf/c.t110['mva']*100:.0f}%"])
    rows.append(["合计", f"{n_int} 回", f"{int(round(n_int*0.85/2))} 组",
                 f"{n_int*mwf:.0f} MW", f"{n_int*mwf/(c.t110['mva']*nper)*100:.0f}%"])
    cw = [24, 28, 28, 32, 40]
    yy = ty
    for i, r in enumerate(rows):
        yy -= 11.0
        xx = tx
        for j, cell in enumerate(r):
            s.rect(xx, yy, cw[j], 11.0, lw=0.2, color=7)
            if i == 0 or i == len(rows) - 1:
                s.rect(xx, yy, cw[j], 11.0, lw=0, fill=252)
            T(s, xx + cw[j] / 2, yy + 5.5, cell, 1.35, al="center")
            xx += cw[j]
    s.text(tx, yy - 5, f'单回 {mwf:.1f}MW · 环网率 85% · 中性点经小电阻接地 40A', h=1.2,
           align="left", color=8)

    # 短路
    s.rect(190, 30, 176, 68, lw=0.4, color=7, fill=15)
    T(s, 200, 88, "短路电流校验", 1.5, al="left", c=1)
    T(s, 200, 76, f'110kV 母线  {c.ik110:.1f} kA / 31.5 kA', 1.35, al="left", c=7)
    T(s, 200, 65, f'10kV 分列   {c.ik10s:.1f} kA / {c.k10_allow:.0f} kA', 1.35, al="left", c=7)
    T(s, 200, 54, f'10kV 并列   {c.ik10p:.1f} kA / 20 kA', 1.35, al="left", c=7)
    T(s, 200, 43, "配变单台 1,000kVA / 箱变 800kVA", 1.3, al="left", c=7)
    T(s, 200, 33, "10kV 须分列运行、母联闭锁", 1.25, al="left", c=1)

    s.to_png(path.replace(".pdf", ".png"), dpi=140)
    s.to_pdf(path)
    return path


def _dim(s, x1, x2, y, txt, vert=False):
    if vert:
        s.line(x1, y - 0, x1, y, lw=0.1, color=8)
        s.line(x1 - 2, x1 if False else y - 2, x1 + 2, y - 2, lw=0.25, color=8)
    else:
        s.line(x1, y, x2, y, lw=0.25, color=8)
        s.line(x1, y - 2, x1, y + 2, lw=0.25, color=8)
        s.line(x2, y - 2, x2, y + 2, lw=0.25, color=8)
        s.text((x1 + x2) / 2, y + 3.2, txt, h=1.45, align="center", color=8)


def _dimv(s, x, y1, y2, txt):
    s.line(x, y1, x, y2, lw=0.25, color=8)
    s.line(x - 2, y1, x + 2, y1, lw=0.25, color=8)
    s.line(x - 2, y2, x + 2, y2, lw=0.25, color=8)
    s.text(x - 3.2, (y1 + y2) / 2, txt, h=1.45, align="right", color=8, rot=90)


def draw_sect(c, path):
    W, H = 594, 420
    s = Sheet(W, H, scale=1.0, name="电缆通道断面", no="G-03")
    s.add_frame(project=c.name + "城市电网（参数化生成）",
                subtitle="10kV 电缆通道断面图（排管 / 电缆沟 / 隧道）", designed="张鸿鑫",
                drawn="张鸿鑫", checked="—", date="2026-12-04",
                drawing_no="G-03", scale_text="1:25", stage="施工图设计",
                rev_no="A", rev_date="2026-12-04", rev_desc="自动生成")
    T(s, 40, 398, "10kV 电缆通道断面图", 3.4, "left", c=1)
    T(s, 40, 387, f'出线 {c.n10} 回  电缆化率 60%  主干 YJV22-8.7/15 3×240', 1.5, "left", c=8)
    K = 40.0
    GY = 218
    # ① 排管
    x0 = 52
    s.line(x0 - 10, GY, x0 + 110, GY, lw=0.9, color=7)
    s.rect(x0, GY - 1.2 * K, 2.4 * K, 1.2 * K, lw=0.55, color=1)
    for i in range(4):
        for j in range(2):
            cx = x0 + 8 + i * 11
            cy = GY - 1.2 * K + 8 + j * 11
            s.circle(cx, cy, 4.0, lw=0.35, color=5)
            s.circle(cx, cy, 2.4, lw=0.3, color=1)
            s.circle(cx, cy, 1.1, lw=0.2, color=1)
    _dim(s, x0, x0 + 2.4 * K, GY + 12, "2400")
    _dimv(s, x0 - 8, GY - 1.2 * K, GY, "1200")
    T(s, x0 + 48, GY - 1.2 * K - 12, "① 排管敷设（4×2 孔 φ200）", 1.6, c=1)
    T(s, x0 + 48, GY - 1.2 * K - 21, "混凝土包封 C20，管顶埋深 ≥0.7m", 1.4, c=8)
    # ② 电缆沟
    x1 = 225
    s.line(x1 - 10, GY, x1 + 75, GY, lw=0.9, color=7)
    s.rect(x1, GY - 1.0 * K, 1.4 * K, 1.0 * K, lw=0.55, color=1)
    s.line(x1 + 4, GY - 0.15 * K, x1 + 1.4 * K - 4, GY - 0.15 * K, lw=0.5, color=7)
    for k in range(6):
        cx = x1 + 10 + k * 7.5
        s.circle(cx, GY - 0.15 * K - 4, 3.2, lw=0.3, color=5)
    for k in range(4):
        cx = x1 + 14 + k * 9
        s.circle(cx, GY - 1.0 * K + 6, 3.2, lw=0.3, color=3)
    _dim(s, x1, x1 + 1.4 * K, GY + 12, "1400")
    _dimv(s, x1 - 8, GY - 1.0 * K, GY, "1000")
    T(s, x1 + 28, GY - 1.0 * K - 12, "② 砖砌电缆沟（1400×1000）", 1.6, c=1)
    T(s, x1 + 28, GY - 1.0 * K - 21, "沟壁 MU10 砖 M7.5 砂浆，盖板 C25", 1.4, c=8)
    # ③ 隧道
    x2 = 400
    s.line(x2 - 12, GY, x2 + 108, GY, lw=0.9, color=7)
    s.rect(x2, GY - 2.2 * K, 2.4 * K, 2.2 * K, lw=0.6, color=1)
    s.line(x2 + 6, GY - 2.2 * K + 10, x2 + 2.4 * K - 6, GY - 2.2 * K + 10, lw=0.4, color=7)
    for side in (0, 1):
        for lv in range(3):
            yy = GY - 0.55 * K - lv * 0.55 * K
            bx = x2 + 3 if side == 0 else x2 + 2.4 * K - 12
            s.line(bx, yy, bx + 9, yy, lw=0.6, color=7)
            s.circle(bx + 4.5, yy + 3.2, 3.0, lw=0.3, color=5 if side == 0 else 3)
    _dim(s, x2, x2 + 2.4 * K, GY + 12, "2400")
    _dimv(s, x2 - 10, GY - 2.2 * K, GY, "2200")
    T(s, x2 + 48, GY - 2.2 * K - 12, "③ 电缆隧道（2400×2200）", 1.6, c=1)
    T(s, x2 + 48, GY - 2.2 * K - 21, "钢筋混凝土 C30，双侧支架 6 层", 1.4, c=8)
    # 说明
    s.rect(40, 40, 510, 56, lw=0.45, color=7, fill=15)
    lines = ["1. 断面比例 1:25，尺寸单位 mm。",
             "2. 排管适用于道路下穿越段，沟适用于人行道及绿化带，隧道用于主干通道（≥12 回）。",
             "3. 电缆支架间距 ≤1.0m，层间净距 ≥250mm，最下层距沟底 ≥150mm。",
             "4. 隧道内设照明、排水、通风及火灾报警，每 50m 设防火隔墙。"]
    yy = 88
    for ln in lines:
        s.text(46, yy, ln, h=1.45, align="left", color=7)
        yy -= 12
    s.to_png(path.replace(".pdf", ".png"), dpi=140)
    s.to_pdf(path)
    return path


def draw_room(c, path):
    W, H = 594, 420
    s = Sheet(W, H, scale=1.0, name="配电室平面", no="G-04")
    s.add_frame(project=c.name + "城市电网（参数化生成）",
                subtitle="10kV 配电室平面布置及低压系统图", designed="张鸿鑫",
                drawn="张鸿鑫", checked="—", date="2026-12-04",
                drawing_no="G-04", scale_text="1:50", stage="施工图设计",
                rev_no="A", rev_date="2026-12-04", rev_desc="自动生成")
    T(s, 40, 398, "10kV 配电室平面布置图", 3.4, "left", c=1)
    T(s, 40, 387, "典型 2×800kVA 配电站   建筑面积 12m×8m   层高 4.5m", 1.5, "left", c=8)
    K = 20.0
    X0, Y0 = 80, 180
    s.rect(X0, Y0, 240, 160, lw=0.9, color=1)
    # 高压柜
    for i in range(10):
        s.rect(X0 + 6 + i * 16, Y0 + 138, 14, 20, lw=0.35, color=5, fill=254)
    T(s, X0 + 84, Y0 + 132, "10kV 高压柜 10 面（进线 2 · 馈线 6 · 母联 1 · PT 1）", 1.35, c=5)
    # 变压器
    for i, cx in enumerate([135, 255]):
        s.rect(cx - 20, Y0 + 62, 40, 40, lw=0.55, color=1, fill=252)
        s.line(cx - 20, Y0 + 62, cx + 20, Y0 + 102, lw=0.3, color=1)
        s.line(cx - 20, Y0 + 102, cx + 20, Y0 + 62, lw=0.3, color=1)
        T(s, cx, Y0 + 52, f'T{i+1}  800kVA', 1.4, c=1)

    # 低压柜
    for i in range(8):
        s.rect(X0 + 120 + i * 14, Y0 + 6, 12, 20, lw=0.35, color=3, fill=253)
    T(s, X0 + 176, Y0 + 32, "低压柜 8 面（0.4kV）", 1.3, c=3)
    # 值班室
    s.rect(X0, Y0, 62, 50, lw=0.55, color=7)
    T(s, X0 + 31, Y0 + 30, "值班室", 1.45, c=7)
    T(s, X0 + 31, Y0 + 20, "3.0m×2.5m", 1.2, c=8)
    # 门
    s.rect(X0 + 237, Y0 + 100, 6, 26, lw=0, fill=15)
    s.line(X0 + 240, Y0 + 100, X0 + 240, Y0 + 126, lw=0.5, color=1)
    s.line(X0 + 240, Y0 + 126, X0 + 218, Y0 + 126, lw=0.3, color=8, dash="dash")
    T(s, X0 + 246, Y0 + 113, "大门", 1.25, al="left", c=1)
    _dim(s, X0, X0 + 240, Y0 - 22, "12000")
    _dimv(s, X0 - 14, Y0, Y0 + 160, "8000")

    # 右侧：低压系统
    bx = 356
    T(s, bx, 350, "低压配电系统（单线）", 1.6, al="left", c=1)
    s.line(bx, 328, bx + 196, 328, lw=1.3, color=3)
    T(s, bx - 4, 330, "0.4kV", 1.35, al="right", c=3)
    for i in range(6):
        x = bx + 18 + i * 30
        s.line(x, 328, x, 314, lw=0.4, color=3)
        s.rect(x - 4, 306, 8, 8, lw=0.35, color=3, fill=15)
        s.line(x, 306, x, 296, lw=0.4, color=3)
        T(s, x, 290, f'AP{i+1}', 1.2, c=3)
    T(s, bx + 8, 342, "T1/T2 母线分段 · 母联 BZT ≤0.5s", 1.3, al="left", c=3)
    # 技术参数
    s.rect(bx, 140, 196, 116, lw=0.45, color=7, fill=15)
    T(s, bx + 98, 244, "配电室技术参数", 1.5, c=1)
    items = ["建筑面积   96 m²", "层高      4.5 m", "高压柜    10 面",
             "变压器    2×800 kVA", "低压柜    8 面", "接地电阻  ≤4 Ω",
             "通风      机械排风 6 次/h", "消防      干粉 + 气溶胶"]
    yy = 232
    for it in items:
        s.text(bx + 8, yy, it, h=1.35, align="left", color=7)
        yy -= 11
    s.to_png(path.replace(".pdf", ".png"), dpi=140)
    s.to_pdf(path)
    return path


def draw_prot(c, path):
    """G-05 继电保护配置及定值表（2.41.0：定值由算例参数计算）"""
    W, H = 594, 420
    s = Sheet(W, H, scale=1.0, name="保护配置", no="G-05")
    s.add_frame(project=c.name + "城市电网（参数化生成）",
                subtitle="继电保护配置及定值表", designed="张鸿鑫",
                drawn="张鸿鑫", checked="—", date="2026-12-04",
                drawing_no="G-05", scale_text="—", stage="施工图设计",
                rev_no="B", rev_date="2026-12-04", rev_desc="定值参数化")
    T(s, 40, 400, "继电保护配置及定值表", 3.4, "left", c=1)
    T(s, 40, 389, "220kV 双套主保护 · 110kV 距离/光差 · 10kV 过流速断 · 小电阻接地零序",
      1.5, "left", c=8)

    # 表 1：保护配置原则
    T(s, 40, 374, "1  保护配置原则（按电压等级）", 1.75, "left", c=1)
    rows = [["保护对象", "主保护", "后备保护", "自动装置"],
            ["220kV 线路", "光纤纵差（双套）", "距离、零序方向", "重合闸"],
            ["220kV 母线", "母差（双套）", "断路器失灵", "—"],
            ["220kV 主变", "纵差（双套）、瓦斯", "过流、零序", "有载调压"],
            ["110kV 线路", "距离 / 光差", "过流、零序", "重合闸"],
            ["110kV 内桥", "—", "过流、零序", "桥备自投"],
            ["10kV 馈线", "过流、速断", "零序", "一次重合闸"],
            ["10kV 电容器", "过流、过压", "不平衡电压", "自动投切"]]
    cw = [78, 154, 144, 110]
    yy = 362
    for i, r in enumerate(rows):
        hh = 13.2
        yy -= hh
        xx = 40
        for j, cell in enumerate(r):
            s.rect(xx, yy, cw[j], hh, lw=0.22, color=7)
            if i == 0:
                s.rect(xx, yy, cw[j], hh, lw=0, fill=252)
            T(s, xx + 2.5, yy + hh / 2, cell, 1.7, al="left" if j == 0 else "center")
            xx += cw[j]

    # 表 2：定值表（按参数算）
    from . import prot as _prot
    PT = _prot.table(c)
    T(s, 40, 247, f"2  定值表（{PT['s220']:.0f}MVA 与 {PT['s110']:.0f}MVA 主变，"
                  f"220kV 侧 Ie={PT['ie']['220']:.0f}A）", 1.75, "left", c=1)
    rows2 = [["保护", "一次定值", "CT 变比", "二次定值", "时间"]]
    for r in PT["rows"]:
        prim = f"{r['primary']:,.1f}A" if r["primary"] < 1000 else f"{r['primary']:,.0f}A"
        rows2.append([r["name"], prim, f"{r['ct']:.0f}/1",
                      f"{r['secondary']:.2f}A", r["time"]])
    cw2 = [146, 84, 62, 62, 48]
    yy = 241
    for i, r in enumerate(rows2):
        hh = 13.0
        yy -= hh
        xx = 40
        for j, cell in enumerate(r):
            s.rect(xx, yy, cw2[j], hh, lw=0.2, color=7)
            if i == 0:
                s.rect(xx, yy, cw2[j], hh, lw=0, fill=252)
            T(s, xx + 1.8, yy + hh / 2, cell, 1.6, al="left" if j in (0, 4) else "center")
            xx += cw2[j]
    s.text(40, yy - 5, "二次基准 1A；CT 按 1.2Ie 取标准档；差动须按接线组别做平衡系数折算",
           h=1.25, align="left", color=8)

    # 单线示意
    bx, y0 = 462, 190
    T(s, bx, y0 + 28, "保护二次回路（单线）", 1.5, "left", c=1)
    s.line(bx, y0, bx + 108, y0, lw=1.1, color=1)
    for x, nm in [(bx + 20, "TA"), (bx + 66, "TV")]:
        s.circle(x, y0, 4.5, lw=0.35, color=1, fill=15)
        T(s, x, y0 + 8, nm, 1.3, c=1)
    s.rect(bx + 88, y0 - 7, 14, 14, lw=0.4, color=1, fill=15)
    s.line(bx + 88, y0 - 7, bx + 102, y0 + 7, lw=0.25, color=1)
    s.line(bx + 88, y0 + 7, bx + 102, y0 - 7, lw=0.25, color=1)
    s.rect(bx, y0 - 56, 62, 30, lw=0.5, color=5, fill=253)
    T(s, bx + 31, y0 - 28, "保护柜", 1.35, c=5)
    T(s, bx + 3, y0 - 38, "距离 / 光差", 1.15, al="left", c=7)
    s.line(bx + 20, y0 - 5, bx + 20, y0 - 26, lw=0.4, color=6)
    s.line(bx + 66, y0 - 5, bx + 44, y0 - 26, lw=0.4, color=6)
    s.rect(bx + 70, y0 - 56, 38, 30, lw=0.5, color=2, fill=253)
    T(s, bx + 89, y0 - 28, "操作箱", 1.25, c=2)
    T(s, bx + 72, y0 - 38, "跳闸 / 防跳", 1.0, al="left", c=7)
    s.line(bx + 62, y0 - 41, bx + 70, y0 - 41, lw=0.4, color=5)
    s.line(bx + 108, y0 - 41, bx + 118, y0 - 41, lw=0.4, color=2)
    s.line(bx + 118, y0 - 41, bx + 118, y0 - 3, lw=0.4, color=2)
    T(s, bx + 4, y0 - 68, "TA 5A / TV 100V，二次额定 1A", 1.15, "left", c=8)

    # 说明
    s.rect(40, 26, 506, 64, lw=0.45, color=7, fill=15)
    lines = ["1. 220kV 线路、母线、主变主保护双重化，两套保护 TA 绕组、直流电源、跳闸回路独立。",
             "2. 110kV 采用距离或光差主保护，配三相一次重合闸，时间 1.0s。",
             "3. 10kV 经 40A 小电阻接地，馈线零序 8A/0.3s 跳闸，与接地变零序级差配合。",
             "4. 全部装置接入 IEC 61850 过程层网络，支持 GOOSE 跳闸与 SV 采样。",
             "5. 定值按算例主变容量计算，须经短路电流全方式校验并现场复核，本表为设计值。"]
    yy = 80
    for ln in lines:
        s.text(46, yy, ln, h=1.3, align="left", color=7)
        yy -= 11.6
    s.to_png(path.replace(".pdf", ".png"), dpi=140)
    s.to_pdf(path)
    return path


def report(c, path):
    from . import docxlib
    from .docxlib import new_doc, build
    from docx.shared import Pt
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    doc = new_doc()
    H, P, NOTE, EQ, TABLE, BULLET, footer = build(doc)
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(c.name + "城市电网"); r.font.size = Pt(22); r.font.bold = True
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("参数化生成 · 技术指标报告"); r.font.size = Pt(15)
    _SN = {"urban": "城区/新区口径", "county": "县域口径", "metro": "中心城区口径"}
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(f'统计口径：{_SN.get(c.scope, c.scope)}　'
                  f'（每 110kV 站供荷 {c.mw_per110:.1f} MW，密度判据 '
                  f'{c.den_min:g}~{c.den_max:g} MW/km²）')
    r.font.size = Pt(9.5); r.font.color.rgb = docxlib.GREY
    doc.add_paragraph()
    H("1  输入参数", 1)
    TABLE([["项目", "取值"],
           ["规划面积", f'{c.c["area_km2"]} km²（{c.c["width_km"]}×{c.c["height_km"]}）'],
           ["同时率", f'{c.sim}'],
           ["系统短路容量", f'{c.sk} MVA'],
           ["220kV 线路长度", f'{c.line} km'],
           ["220kV 主变", f'{c.n_per_station}×{c.t220["mva"]}MVA'
                          + ("" if c.n_per_station > 1 else "（单台，无 N-1）")],
           ["单位造价", f'{c.cost} 元/kW']],
          [6, 9], "表 1-1  输入参数", 9)
    H("2  负荷预测", 1)
    TABLE([["分区", "面积(km²)", "负荷密度(MW/km²)", "毛负荷(MW)", "规划负荷(MW)"]]
          + c.rows() + [["合计", f'{c.c["area_km2"]}', f'{c.den/c.sim:.2f}',
                         f'{c.gross:.1f}', f'{c.load:.1f}']],
          [4.2, 3.0, 4.2, 3.0, 3.2], "表 2-1  分区负荷预测", 9)
    P(f'规划最大负荷 {c.load:.1f}MW，负荷密度 {c.den:.2f}MW/km²。')
    H("3  负荷分级与应急电源", 1)
    from .classify import Classify
    _k = Classify(c)
    _g = _k.gen
    TABLE([["等级", "负荷(MW)", "占比", "供电要求"]] + _k.summary()[:4],
          [5.0, 2.4, 2.0, 8.2], "表 3-1  负荷分级", 8)
    P(f'一级负荷 {_k.total["g1"]:.1f}MW，其中特别重要 {_k.total["special"]:.2f}MW；'
      f'二级 {_k.total["g2"]:.1f}MW；三级 {_k.total["g3"]:.1f}MW；'
      f'其中消防负荷 {_k.total["fire"]:.2f}MW，按最不利工况全额保障。')
    EQ(f'应急负荷 = {_k.total["special"]:.2f} + {_k.total["fire"]:.2f} × 0.8 = {_g["p_need"]:.2f} MW')
    P(f'按降容系数 0.8 计，装机需 {_g["s_need"]:.2f}MW。分散设 {_g["n_site"]} 处'
      f'（{c.n110} 座 110kV 站 + 2 处重要用户），每处 2×{_g["unit_kw"]}kW，'
      f'共 {_g["n_total"]} 台、{_g["inst"]:.0f}MW，备用率 {_g["reserve"]*100:.1f}%，'
      f'储油 {_g["oil_t"]:.0f}t（8h 满载）。')
    H("4  变电站配置", 1)
    _rows4 = [["电压等级", "座数", "单站容量", "总容量(MVA)", "容载比"]]
    if c.t500:
        _rows4.append(["500kV", f'{c.n500}',
                       f'{c.t500.get("n_per", 2)}×{c.t500["mva"]}MVA',
                       f'{c.cap500:.0f}', f'{c.r500:.2f}'])
    _cap_txt = (f'{c.n_per_station}×{c.t220["mva"]}MVA' if not getattr(c, "t220_mix", None)
                else " + ".join(f'{v}×{int(k)}MVA' for k, v in sorted(
                    c.t220_mix.items(), key=lambda x: -x[0]) if v))
    _rows4.append(["220kV", f'{c.n220}', _cap_txt, f'{c.cap220:.0f}', f'{c.r220:.2f}'])
    _rows4.append(["110kV", f'{c.n110}', f'{c.n_per110}×{c.t110["mva"]}MVA',
                   f'{c.cap110:.0f}', f'{c.r110:.2f}'])
    if getattr(c, "n35", 0):
        _rows4.append(["35kV", f'{c.n35}', f'{c.t35["n_per"]}×{c.t35["mva"]}MVA',
                       f'{c.cap35:.0f}', f'{c.r35:.2f}'])
    TABLE(_rows4, [3.4, 2.6, 3.6, 3.6, 3.0], "表 4-1  变电站配置", 9)
    if getattr(c, "n35", 0):
        P(f'110kV 与 35kV 合计 {c.n110 + c.n35} 座，高压配网综合容载比 '
          f'{c.r_hv:.2f}（上海核心区实测 2.62，福田型无 35kV 层故不适用）。')
    P(f'10kV 出线 {c.n10} 回。')
    H("5  短路电流校验", 1)
    _rows5 = [["短路点", "计算值(kA)", "设备耐受(kA)", "结论"]]
    if c.t500:
        _rows5.append(["500kV 母线", f'{c.ik500:.1f}', "63",
                       "合格" if c.ik500 <= 63 else "超限"])
    _rows5 += [["220kV 母线", f'{c.ik220:.1f}', "40", "合格" if c.ik220 <= 40 else "超限"],
           ["110kV 母线", f'{c.ik110:.1f}', "31.5", "合格" if c.ik110 <= 31.5 else "超限"],
           ["10kV 母线（分列）", f'{c.ik10s:.1f}', f'{c.k10_allow:.0f}',
            "合格" if c.ik10s <= c.k10_allow else "超限"],
           ["10kV 母线（并列）", f'{c.ik10p:.1f}', "20",
            "合格" if c.ik10p <= 20 else "超限，须分列"]]
    TABLE(_rows5, [4.6, 3.4, 4.0, 4.0], "表 5-1  短路电流校验", 9)
    if c.ik10s > c.k10_allow:
        from . import reactor as _rx
        _r = _rx.auto(c)
        H("5.1  限流电抗器选型", 2)
        P(f'10kV 分列短路电流 {c.ik10s:.1f}kA 超出 {c.k10_allow:.0f}kA 限值。'
          f'主变高-低阻抗已达 {c.t220.get("uk_hl", .36)*100:.0f}%，继续提高将明显推高造价与负载损耗，'
          f'故在主变 10kV 侧串入限流电抗器。按主变 10kV 绕组容量估算回路额定电流，'
          f'反算所需电抗率后取标准档：')
        TABLE([["项目", "数值", "说明"],
               ["回路额定电流", f'{_r["i_rated"]:.0f} A', f'主变 10kV 绕组 {c.t220["mva"]/3:.0f}MVA'],
               ["所需电抗率", f'{_r["rate_calc"]:.2f} %', '按目标短路电流反算'],
               ["选用电抗率", f'{_r["rate_pick"]} %', '标准档'],
               ["电抗值（每相）", f'{_r["x_pick_ohm"]:.4f} Ω', f'标幺 {_r["x_pick_pu"]:.4f}'],
               ["装后短路电流", f'{_r["ik_after"]:.2f} kA', f'降 {_r["reduction"]:.2f}kA，限值 {c.k10_allow:.0f}kA'],
               ["正常运行压降", f'{_r["dv_pct"]:.2f} %', '由主变有载调压补偿'],
               ["有功损耗", f'{_r["loss_kw"]:.0f} kW', '按 Q=40 估算']],
              [3.4, 3.2, 6.4], "表 5-2  限流电抗器选型", 9)
        P(f'结论：选用干式空心限流电抗器 {_r["rate_pick"]}%、{_r["i_rated"]:.0f}A、10kV，'
          f'每相 {_r["x_pick_ohm"]:.4f}Ω。装设后 10kV 母线短路电流 '
          f'{_r["ik_after"]:.2f}kA，满足 {c.k10_allow:.0f}kA 要求；'
          f'正常运行压降 {_r["dv_pct"]:.2f}%，由主变有载调压分接头补偿，'
          f'年损耗约 {_r["loss_kw"]*8760/10000:.1f} 万 kWh。')
    H("6  校核结果", 1)
    from . import check as _ck
    issues = _ck.run(c)
    sm = _ck.summary(issues)
    P(f'按 {len(issues)} 条规则逐项校验：通过 {sm["pass"]} 项，不通过 {sm["fail"]} 项'
      f'（严重 {sm["error"]}、告警 {sm["warn"]}、提示 {sm["info"]}）。')
    rows = [["编号", "校核项", "计算值", "限值", "结论"]]
    for i in issues:
        v = "—" if i["value"] is None else (f'{i["value"]:.2f}' if isinstance(i["value"], float) else str(i["value"]))
        rows.append([i["id"], i["item"], v, i["limit"],
                     "通过" if i["ok"] else ("超限" if i["level"] == "error" else "偏离")])
    TABLE(rows, [1.8, 5.4, 3.2, 3.4, 2.2], "表 6-1  校核结果", 8)
    if sm["bad"]:
        P("不通过项说明：")
        for i in sm["bad"]:
            BULLET(f'{i["id"]} {i["item"]}：计算值 {i["value"]:.2f}，限值 {i["limit"]}，'
                   f'{i["why"]}。依据 {i["basis"]}。建议：{i["advice"]}。')

    H("7  供电可靠性", 1)
    from .reliability import Reliability
    _r = Reliability(c)
    _ok, _tot = _r.n1_pass()
    TABLE([["指标", "计算值", "说明"],
           ["SAIDI", f'{_r.saidi:.2f} h/户·年', "用户平均停电时间"],
           ["SAIFI", f'{_r.saifi:.2f} 次/户·年', "用户平均停电次数"],
           ["ASAI", f'{_r.asai*100:.4f}%', "供电可用率"],
           ["ENS", f'{_r.ens:.0f} MWh/年', "年缺供电量"],
           ["N-1 校验", f'{_ok}/{_tot} 通过', "逐元件开断，允许 1.3 倍短时过载"]],
          [3.4, 4.4, 9.0], "表 7-1  可靠性指标", 9)
    _ga = _r.grade_avail()
    _sp = "≥99.9999" if _ga["special"] > 0.999999 else f'{_ga["special"]*100:.4f}'
    P(f'分级保障率：特别重要 {_sp}%、一级 {_ga["g1"]*100:.4f}%、'
      f'二级 {_ga["g2"]*100:.4f}%、三级 {_ga["g3"]*100:.4f}%。'
      f'最大单项为 10kV 电缆（{_r.saidi_cable:.2f}h，占 {_r.saidi_cable/_r.saidi*100:.0f}%）。')
    H("8  新能源与碳排放", 1)
    from .green import Green
    _gr = Green(c)
    TABLE([["项目", "数值", "说明"],
           ["分布式光伏（实际开发）", f'{_gr.pv_cap:.0f} MWp', f'理论 {_gr.pv_theory:.0f} MWp，开发率 30%'],
           ["年发电量", f'{_gr.pv_gen:.2f} 亿 kWh', f'{_gr.hours} 等效小时'],
           ["光伏渗透率", f'{_gr.pen*100:.1f}%', "占全社会用电量"],
           ["储能配置", f'{_gr.st_p:.0f} MW / {_gr.st_e:.0f} MWh', "光伏装机的 15%，2 小时"],
           ["节假日反送功率", f'{_gr.reverse:.0f} MW', "超出储能吸纳能力，须限出力"],
           ["碳减排", f'{_gr.co2_cut:.1f} 万吨/年', f'降 {_gr.cut_rate*100:.1f}%，物理减排 {_gr.co2_pv:.1f}']],
          [4.6, 4.4, 7.8], "表 8-1  新能源与碳指标", 8.5)
    P(f'年用电 {_gr.demand:.2f} 亿 kWh，光伏 {_gr.pv_gen:.2f} 亿 kWh，外购 {_gr.demand-_gr.pv_gen:.2f} 亿 kWh。'
      f'基准线碳排 {_gr.co2_base:.1f} 万吨，规划年 {_gr.co2_base-_gr.co2_cut:.1f} 万吨。')
    H("9  需求响应", 1)
    from .dr import DR
    _dr = DR(c, _gr)
    TABLE([["项目", "数值", "说明"],
           ["可调资源合计", f'{_dr.flex_sum:.0f} MW', "空调、EV、工业、数据中心、储能"],
           ["削峰能力", f'{_dr.cut:.1f} MW', f'占尖峰 {_dr.cut_rate*100:.1f}%，可实现率 50%'],
           ["填谷能力", f'{_dr.fill:.0f} MW', f'匹配节假日反送 {_gr.reverse:.0f}MW'],
           ["替代电网投资", f'{_dr.save:,.0f} 万元', f'等效 {_dr.station_equiv:.2f} 座 110kV 站'],
           ["削减后容载比", f'{_dr.r220_new:.2f}', f'由 {c.r220:.2f} 提升']],
          [4.4, 4.2, 8.4], "表 9-1  需求响应配置", 8.5)
    P(f'削峰 {_dr.cut:.1f}MW 后有效尖峰 {_dr.eff_load:.1f}MW，N-1 裕度由 12.8% 扩至约 30%。'
      f'需求响应定位于延缓扩容，不计入 N-1 物理容量。')
    H("10  投资估算", 1)
    EQ(f'总投资 = {c.load:.0f}MW × 1,000 × {c.cost} 元/kW = {c.inv:,.0f} 万元')
    P(f'单位投资 {c.cost} 元/kW，静态投资 {c.inv:,.0f} 万元（约 {c.inv/10000:.1f} 亿元）。')
    _ri = [["分项", "座数", "单价(万元/座)", "合计(万元)", "占比"]]
    _ri.append(["220kV 站", f'{c.n220}', f'{c.st_cost:,}', f'{c.st_220:,.0f}',
                f'{c.st_220/c.inv*100:.1f}%'])
    _ri.append(["110kV 站", f'{c.n110}', f'{c.st_cost_110:,.0f}', f'{c.st_110:,.0f}',
                f'{c.st_110/c.inv*100:.1f}%'])
    if getattr(c, "n35", 0):
        _ri.append(["35kV 站", f'{c.n35}', f'{c.st_cost_35:,.0f}', f'{c.st_35:,.0f}',
                    f'{c.st_35/c.inv*100:.1f}%'])
    _ri.append(["线路 + 配网 + 其他", "—", "—", f'{c.other_inv:,.0f}',
                f'{c.other_inv/c.inv*100:.1f}%'])
    _ri.append(["合计", "—", "—", f'{c.inv:,.0f}', "100%"])
    TABLE(_ri, [4.6, 1.8, 3.4, 3.6, 2.2], "表 10-1  投资分解", 8.5)
    P(f'站本体合计 {c.st_all:,.0f} 万元，占静态投资 {c.st_ratio:.1f}%；'
      f'线路、配网与二次等其他部分 {c.other_inv:,.0f} 万元。')
    P(f'220kV 变电站本体投资按 {c.st_cost:,} 万元/座计，{c.n220} 座合计 '
      f'{c.st_total:,.0f} 万元，折算 {c.st_unit:.1f} 万元/MVA。'
      f'校准样本均值 46.8 万元/MVA（区间 36.1~63.0），本项目偏差 '
      f'{(c.st_unit/46.8-1)*100:+.1f}%。')

    H("11  经济性", 1)
    from .econ import Econ
    _e = Econ(c, _gr)
    TABLE([["指标", "计算值", "判据"],
           ["静态回收期", f'{_e.payback:.1f} 年', "≤ 15 年"],
           ["内部收益率", f'{_e.irr*100:.2f}%', "≥ 6%（配电网基准）"],
           ["净现值（6%）", f'{_e.npv:,.0f} 万元', "> 0"],
           ["度电投资成本", f'{_e.unit_cost:.4f} 元/kWh', "对比输配电价 0.10~0.15"]],
          [4.4, 4.6, 8.0], "表 11-1  财务指标", 9)
    P(f'年售电 {_e.energy/1e4:.2f} 亿 kWh，价差 {_e.spread:.2f} 元/kWh，年收入 {_e.rev:,.0f} 万元；'
      f'运维 {_e.om:,.0f}、折旧 {_e.dep:,.0f}，年经营现金流 {_e.cf:,.0f} 万元。'
      f'全寿命成本 {_e.lcc:,.0f} 万元。')

    H("12  潮流与电压", 1)
    from . import powerflow as _pf
    _r = _pf.assess(c)
    _f, _l, _q = _r["feeder"], _r["loss"], _r["reactive"]
    TABLE([["指标", "计算值", "判据"],
           ["馈线首端负荷", f'{_r["per_feeder_mw"]:.2f} MW', f'共 {c.n10} 回'],
           ["供电半径", f'{c.radius10:.2f} km', "≤ 3 km"],
           ["末端电压", f'{_f["v_end"]:.4f} pu', "≥ 0.93"],
           ["全线压降", f'{_f["drop_pct"]:.2f}%', "≤ 7%"],
           ["中压线损率", f'{_f["loss_pct"]:.2f}%', "参考 2%~4%"],
           ["综合网损率", f'{_l["rate"]:.2f}%', "参考 4%~6%（含三相不平衡）"],
           ["无功补偿需求", f'{_q["need"]:.0f} Mvar', f'{_q["banks"]} 组 × 6Mvar']],
          [4.4, 4.6, 8.0], "表 12-1  潮流与电压指标", 9)
    P(f'按均布负荷前推回代，末端电压 {_f["v_end"]:.4f} pu，全线压降 {_f["drop_pct"]:.2f}%；'
      f'网损由变压器空载 {_l["p0"]:.1f}MW、变压器负载 {_l["pk"]:.1f}MW、'
      f'中压线路 {_l["mv"]:.1f}MW、高压线路 {_l["hv"]:.1f}MW 构成，'
      f'合计 {_l["total"]:.1f}MW（{_l["rate"]:.2f}%）。'
      f'若把自然功率因数 {_q["pf_now"]:.2f} 提到 {_q["pf_target"]:.2f}，'
      f'需补无功 {_q["need"]:.0f}Mvar。')
    footer()
    doc.save(path)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--out", default="../参数化生成示例")
    a = ap.parse_args()
    cfg = json.load(open(a.config, encoding="utf-8"))
    os.makedirs(a.out, exist_ok=True)
    c = City(cfg).compute()
    print(f'负荷 {c.load:.1f}MW  220kV {c.n220} 站 容载比 {c.r220:.2f}  '
          f'110kV {c.n110} 站 容载比 {c.r110:.2f}  10kV {c.n10} 回')
    print(f'短路 220kV {c.ik220:.1f}/110kV {c.ik110:.1f}/10kV {c.ik10s:.1f}-{c.ik10p:.1f} kA')
    print(f'投资 {c.inv:,.0f} 万元')
    if c.warn:
        print("警告：")
        for w in c.warn:
            print("  -", w)
    draw_geo(c, os.path.join(a.out, "G-01_地理接线图.pdf"))
    draw_sld(c, os.path.join(a.out, "G-02_220kV主接线图.pdf"))
    draw_sect(c, os.path.join(a.out, "G-03_电缆通道断面图.pdf"))
    draw_room(c, os.path.join(a.out, "G-04_配电室平面图.pdf"))
    draw_prot(c, os.path.join(a.out, "G-05_保护配置图.pdf"))
    report(c, os.path.join(a.out, "技术指标报告.docx"))
    from . import xlsxout
    xlsxout.generate(c, os.path.join(a.out, "设备材料与投资估算.xlsx"))
    from . import check as _ck
    issues = _ck.run(c)
    sm = _ck.summary(issues)
    print(f'校核：{sm["total"]} 项，通过 {sm["pass"]}，不通过 {sm["fail"]}'
          f'（严重 {sm["error"]} / 告警 {sm["warn"]} / 提示 {sm["info"]}）')
    for i in sm["bad"]:
        print(f'  [{i["id"]}] {i["item"]}: {i["value"]:.2f} 限 {i["limit"]} —— {i["advice"]}')
    print("生成完成 ->", a.out)
