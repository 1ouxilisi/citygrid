# -*- coding: utf-8 -*-
"""潮流与电压校核（1.0.0）

规划阶段够用的简化模型：
  1. 中压馈线前推回代 —— 末端电压、沿线电压分布、线损率
  2. 全网损耗估算 —— 变压器损耗 + 线路损耗，给出综合网损率
  3. 无功平衡 —— 按自然功率因数与目标功率因数算补偿容量

不做完整牛顿-拉夫逊的理由：规划阶段没有逐节点负荷与支路参数，
做三相潮流会得到精度很高但依据不实的结果。前推回代只需要
「馈线长度、负荷、导线参数」三个可估的量，误差在工程可接受范围。
"""
import math


def feeder_flow(load_mw, length_km, n_seg=10, u_kv=10.0,
                r_ohm=0.16, x_ohm=0.08, pf=0.92, v_head=1.03,
                tol=1e-6, max_iter=30):
    """均布负荷辐射馈线前推回代

    load_mw   馈线首端负荷（MW）
    length_km 馈线长度（km）
    u_kv      额定线电压（kV），10kV 取 10.0
    r/x_ohm   单位长度电阻/电抗（Ω/km），YJV22-3×400 取 0.16/0.08
    pf        负荷功率因数
    v_head    首端电压（pu）
    """
    n = max(1, int(n_seg))
    R = r_ohm * length_km / n
    X = x_ohm * length_km / n
    p_seg = load_mw / n
    q_seg = p_seg * math.tan(math.acos(max(0.5, min(1.0, pf))))

    V = [v_head] * (n + 1)
    losses = 0.0
    for _ in range(max_iter):
        Vn = [v_head] + [0.0] * n
        losses = 0.0
        for i in range(n):
            p_down = p_seg * (n - i)
            q_down = q_seg * (n - i)
            losses += (p_down ** 2 + q_down ** 2) * R / (u_kv ** 2)
            dV = (p_down * R + q_down * X) / (u_kv * Vn[i])
            Vn[i + 1] = Vn[i] - dV
        if max(abs(Vn[i + 1] - V[i + 1]) for i in range(n)) < tol:
            V = Vn
            break
        V = Vn

    return {
        "v_head": v_head,
        "v_end": V[-1],
        "drop_pct": (v_head - V[-1]) * 100,
        "loss_mw": losses,
        "loss_pct": losses / load_mw * 100 if load_mw else 0.0,
        "v_profile": V,
        "n_seg": n,
        "r_per_km": r_ohm,
        "x_per_km": x_ohm,
    }


def network_loss(city, feeder_kw=None):
    """全网损耗估算：变压器空载 + 负载损耗 + 中压线路损耗 + 高压线路损耗

    feeder_kw 可传入 feeder_flow 的结果；不传则按均布负荷典型值估算。
    """
    n_tr = (getattr(city, "n500", 0) * city.t500.get("n_per", 2) if getattr(city, "t500", None) else 0)
    n_tr += city.n220 * city.n_per_station + city.n110 * 2

    # 变压器：空载 0.3%、负载损耗按负载率平方折算
    cap_tr = getattr(city, "cap500", 0) + city.cap220 + city.cap110
    load_rate = city.load / cap_tr if cap_tr else 0.5
    p0 = cap_tr * 0.003
    pk = cap_tr * 0.010 * (load_rate ** 2)

    # 中压线路
    if feeder_kw is None:
        L = city.n10 * 2 * city.radius10
        feeder_kw = feeder_flow(city.load / max(1, city.n10), city.radius10,
                                n_seg=max(3, int(city.radius10 * 4)))
    loss_mv = feeder_kw["loss_pct"] / 100 * city.load

    # 高压线路（220kV/110kV 环网，按负荷的 0.4% 估）
    loss_hv = city.load * 0.004

    total = p0 + pk + loss_mv + loss_hv
    return {
        "p0": p0, "pk": pk, "mv": loss_mv, "hv": loss_hv,
        "total": total, "rate": total / city.load * 100,
        "load_rate": load_rate,
    }


def reactive_balance(city, pf_now=0.88, pf_target=0.95):
    """无功补偿容量：把自然功率因数提到目标值"""
    p = city.load
    q_now = p * math.tan(math.acos(pf_now))
    q_tgt = p * math.tan(math.acos(pf_target))
    need = max(0.0, q_now - q_tgt)
    # 分档：按 6Mvar 电容器组取整
    banks = math.ceil(need / 6.0)
    return {
        "pf_now": pf_now, "pf_target": pf_target,
        "q_now": q_now, "q_target": q_tgt,
        "need": need, "banks": banks, "cap_installed": banks * 6.0,
        "compensation_ratio": need / p * 100,
    }


def assess(city):
    """一次性给出全部潮流指标"""
    per_feeder = city.load / max(1, city.n10)
    ff = feeder_flow(per_feeder, city.radius10,
                     n_seg=max(3, int(city.radius10 * 4)))
    nl = network_loss(city, ff)
    rb = reactive_balance(city)
    ok = ff["v_end"] >= 0.93
    return {
        "feeder": ff, "loss": nl, "reactive": rb,
        "voltage_ok": ok,
        "per_feeder_mw": per_feeder,
    }
