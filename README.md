# citygrid

[![tests](https://github.com/1ouxilisi/citygrid/actions/workflows/test.yml/badge.svg)](https://github.com/1ouxilisi/citygrid/actions/workflows/test.yml)

**把城市电网规划规则写成软件**：输入面积、分区负荷密度、主变配置，输出 220/110kV 站数与容量、10kV 回数、短路与容载比校核、投资估算和 6 张 A2 图纸。规则外置在 JSON，换标准 / 换场景只改配置。

[一页说明](docs/one-pager-zh.md) · [English](docs/one-pager-en.md) · [3 分钟独立验证](VERIFY.md) · [商用条款](COMMERCIAL.md) · [交付 QC 19 项](QC.md) · [AI 升级原则](AI-UPGRADE.md)

---

## 数字

| 项目 | 结果 |
|---|---|
| 规则 | **内置 20 条规则**（单算例适用 19 条，带条文号与上下限）；**7 项交叉校核**：容载比 / 短路 / N-1 / 通道 / 电压 / 无功 / 保护 |
| 测试 | **337 passed**（`python -m pytest citygrid/tests -q`），31 个测试文件锁定计算层与校核层数字 |
| 四个尺度跑通 | 新建城区 60 km² / 320 MW（2 座 220kV、6 座 110kV）· 县域 25 km² / 118 MW（1 / 3）· 上海西北 390 km² / 5,719 MW（24 / 43，10kV 954 回）· 昆明呈贡 72 km² / 564 MW（2~5 / 12） |
| 性能 | 6 张 A2 + 报告+投资表：4 核云主机 **5.9 s**、Windows 笔记本 16.6 s；容载比 1000 万次抽样：CPU 2.05 s → GPU **0.041 s（49.5×）**，前提是随机数/计算/分位统计全在显存，CPU 生成再搬运只有 0.99× |
| IEC 60909 短路模块 | 10 kV 母线、两台 110/10 kV 变压器、3 根并联电缆：**Ik″ = 38.08 kA，ip = 73.0 kA**（含 §6.3.3 阻抗校正 K_T=0.983；去掉 37.70 kA）；手算交叉校验同公式 27.38 kA，引擎去 K_T 也是 27.38 kA（差 0.00%），加 K_T 27.80 kA——差值就是校正系数 |
| 上海算例规则校核 | 19 项：通过 11、不通过 8（严重 4 / 告警 3 / 提示 1），不隐藏不合格数字 |

---

## Quick start

```bash
pip install -e .
python -m citygrid build -c citygrid/examples/shanghai_shibei.json -o out
python -m citygrid check -c citygrid/examples/shanghai_shibei.json
python -m citygrid explain -c citygrid/examples/shanghai_shibei.json
python -m citygrid sc -i examples/iec60909_10kv.json       # IEC 60909 短路
python -m pytest citygrid/tests -q                         # 337 passed
python -m citygrid --help                                  # 37 个子命令
```

`out/` 产出 6 张 A2 图纸（PDF）、技术指标报告（docx）、设备材料与投资估算（xlsx）；`scripts/pack_delivery.py` 打包成一件活；命令行共 37 个子命令，覆盖 explain / spec / probe / ask / reply / job。

---

## 边界（不能信的地方）

- **不是城市实际规划结论，不是施工图**：算例多由总容量反推，属方案比选深度，不能直接用于报批；图纸为方案至初设深度，不替代设计院施工图；输入负荷密度与站型是否真实由用户负责。
- **上海 43 座 110kV 是反推值**，不是现状网架实测；站级 N-1 风险会向高压层集中，容载比只回答总量够不够，不等于掉一座站扛得住。
- **模型边界**：不覆盖 66kV（只做 220/110/35/10/0.4 kV）；每站供荷不能按密度插值（相关性 R²=0.63）；220kV 容载比在 319 MW 附近存在死区；1000 万次抽样显示落在 1.9–2.0 的概率只有 13%；呈贡案例中 N-1 最小站数与容载比上限互斥，工具列三个方案与代价，不替人选。
- **规范会换版，工具不自动跟**：19 条中 9 条原引 DL/T 5729—2016、DL/T 599—2016 已废止，现按 2023 / 2025 编号引用、限值沿用旧版，新版条文号未逐条核对，报审前必须按现行版本复核。IEC 60909 模块明确不做网状网络、电机/发电机馈入、最小短路电流、热效应 Ith。
- **IEC 模板**：`citygrid sc --template net.xlsx` 导出四张平表（Fault / Sources / Transformers / Cables），工程师填 Excel 即可；`make_sc_report.py` 生成一页 A4 报告，每行阻抗带公式可手算复算。

MIT © 2026 Hongxin Zhang。
