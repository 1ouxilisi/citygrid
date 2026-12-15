# citygrid

[![tests](https://github.com/1ouxilisi/citygrid/actions/workflows/test.yml/badge.svg)](https://github.com/1ouxilisi/citygrid/actions/workflows/test.yml)
[![ruff](https://img.shields.io/badge/lint-ruff-261230)](https://github.com/1ouxilisi/citygrid/actions/workflows/test.yml)

> **一页说明**（这是什么、为什么这么设计、边界在哪）：[中文](docs/one-pager-zh.md) · [English](docs/one-pager-en.md)
>
> **三分钟独立验证**：[VERIFY.md](VERIFY.md) —— 五条命令，每条给出预期输出；算错处会自己暴露。
> [![verify](https://img.shields.io/badge/verify-5%20commands-1F3864)](VERIFY.md)
>
> **要商用，看这两份**：[COMMERCIAL.md](COMMERCIAL.md) —— 范围、验收前置、责任上限、30 天保修，一页可直接进合同
> · [QC.md](QC.md) —— 每次交付前必须过的 17 项检查，一项不过就不发
> · [AI-UPGRADE.md](AI-UPGRADE.md) —— 智能化升级的三条原则：内核不碰模型、模型不产数字、产物可审计

**工程规则，写成软件。**

工程规则平时散在三处：标准条文里、一堆 Excel 里、和某个老工程师的脑子里。第一种要人读，第二种改一个参数全链重做，第三种人一走就没了。这个项目把它们搬到第四处——代码：

20 条规则各带条文号与限值（单算例适用 19 项）　·　7 项交叉校核（容载比 / 短路 / N-1 / 通道 / 电压 / 无功 / 保护）　·　335 项测试　·　4 个真实区域跑通

给一个新区：用地面积、分区负荷密度、主变配置 → 出 220/110kV 站数与容量、10kV 回数、短路与容载比校核、投资估算，以及 6 张 A2 图纸。换城市只换一个 JSON。
每条结论带条文出处；不合规就报偏差、给整改路径、算整改代价，不把不合格的数字藏起来。

城市电网只是被选中的例子，不是题目本身——规则外置成 JSON，换标准、换场景只改配置。

> Engineering rules, written as software. 20 rule clauses with their source article (19 apply per case), 7 cross-checks, 335 tests, four real districts. Give it area, load density and transformer types; get substations, feeders, a compliance table, cost estimates and draw-ready sheets. The grid is the example, not the point.

## 第二套规则：IEC 60909

城网那套规则来自 GB/DL。同一副骨架可以装别的规则——下面是一份按 IEC 60909-0:2016 写的短路电流模块，
用来证明"换标准只改规则"不是一句口号：

```bash
citygrid sc --template net.xlsx                 # 导一张空白输入表，四个 sheet，填完就能跑
citygrid sc -i net.xlsx -o result.xlsx          # 出结果表：汇总 + 逐元件阻抗
citygrid sc -i examples/iec60909_10kv.json      # 也可以直接吃 json
python3 citygrid/examples/make_sc_report.py     # 生成一页 A4 的算例报告
python3 -m pytest citygrid/tests/test_iec60909.py -q   # 335 项测试
```

输入是四张平表（Fault / Sources / Transformers / Cables），不是嵌套 JSON——工程师填 Excel，不填配置文件。

一个 10 kV 母线、两台 110/10 kV 变压器、3 根并联电缆：**Ik″ = 38.08 kA，ip = 73.0 kA**（含 IEC 60909-0 §6.3.3 变压器阻抗校正 K_T = 0.983，去掉校正是 37.70 kA）。
报告里每一行阻抗都带公式，客户拿计算器能复算；另有一条手算交叉校验：同一条公式手算 27.38 kA，引擎去掉 K_T 也是 27.38 kA（差 0.00%），加上 K_T 是 27.80 kA——差值就是校正系数本身，不是误差。

它故意不做的事也写在报告第 6 节：网状网络、电动机与发电机馈入、最小短路电流（保护整定用）、热效应电流 Ith。
宁可说清楚不做什么，也不要给一个看不出边界的数。

## 它解决什么

城市电网规划的标准动作是：定负荷、选站型、排站址、算容载比、校验短路、估投资、画图纸。这套流程多数项目靠 Excel 加 CAD 手搓，换个城市就要重做一遍，参数对不对得上没人复核。

citygrid 把它写成代码。每条结论都能追溯到规范条文或一次可复算的计算；不满足就报偏差、给整改路径、算整改代价，不把不合格的数字藏起来。

## 不是什么

- **不是**某个城市的实际规划结论。算例里的站数、容量多由总容量反推，属于方案比选深度，不能直接用于报批。
- **不是**施工图设计工具。图纸是方案至初设深度，可用于汇报与比选，不替代设计院的施工图。
- 参数对不对，取决于你给的负荷密度与站型是否可信。工具只保证「算法与口径一致、结论可复算」，不保证「输入是真的」。

![上海方案地理接线](docs/screenshots/G-01-地理接线.png)

*上海算例的 220kV（24 座）与 110kV（43 座）布点。密集时按带内交替方向扇出，不是简单环一圈。*

## 快速开始

```bash
pip install -e .
python -m citygrid build -c citygrid/examples/shanghai_shibei.json -o out
```

`out/` 下会得到 6 张 A2 图纸（PDF）、技术指标报告（docx）、设备材料与投资估算（xlsx）。

一件活打包用 `python3 scripts/pack_delivery.py -c <算例.json> --project "<项目名>" -o delivery/`：出图纸、报告、清册、英文备忘录，按 drawings/ report/ memo/ 分好目录并压成 zip，附中英对照的交付说明。短路单算例走另一条路：`python3 scripts/pack_delivery.py --sc <客户填的 xlsx> --project "<项目名>" -o delivery/`，出 `result.xlsx`（Result/Impedance/Meta 三表，全英文）+ 一到两页英文《short-circuit》，里面有按 20/25/31.5/40 kA 档位对照的读数判断和不覆盖范围；这一档没有中文交付物。客户表进来先过 `iec60909.validate_workbook()`：列位、量纲、量级一次查完，不合格就退回并列出全部问题（`sc` 退出码 2，打包不落目录），避免把错数安静地算成交付。跑完在包外另出一份 `<项目名>-message.txt`：发客户的交付消息，Ik″、能过哪一档、余量三处都按本单算好，不用手抄。目录单文案与交付物是否对得上，用 `python3 scripts/check_catalog.py --catalog <文案.md> --pack <包目录> --tier Basic` 查：文案里点名的文件必须真在包里。交付英文客户时用 `python3 scripts/en_memo.py -c <算例.json> -o memo.md`：出一到两页英文发现备忘录（哪些条款没过、差多少、代价在哪），报告本体与图纸仍是中文——条文出处中文才可引用。命令行共 20 个子命令，`python -m citygrid --help` 查看。常用几个：

| 命令 | 作用 |
|---|---|
| `build` | 出全套图纸与报告 |
| `check` | 只跑规范校核，打印 17 项逐条判定 |
| `compare` | 多个算例横向比选 |
| `split35` | 110kV 容量不够时，比较「升主变 / 加站 / 掺 35kV」三条路 |
| `zrel` | 可靠性提升措施的边际收益排序 |
| `baseline` | 合规基线：20 个真实城市，公开数据能判几条、判不到哪一步 |
| `watch` | 规则一变，哪些结论失效（只报变化，不报「我算了一遍」） |

## 四个尺度，同一份代码

| 算例 | 面积 | 峰值负荷 | 220kV | 110kV | 说明 |
|---|---|---|---|---|---|
| `newtown_60km2` | 60 km² | 320 MW | 2 座 | 6 座 | 新建城区，三阶段 2026—2035 |
| `town_25km2` | 25 km² | 118 MW | 1 座 | 3 座 | 县域 |
| `shanghai_shibei` | 390 km² | 5,719 MW | 24 座 | 43 座 | 超大城市，10kV 954 回 |
| `chenggong_72km2` | 72 km² | 564 MW | 2~5 座 | 12 座 | 昆明呈贡，同一份负荷比三套站型 |

换城市只需换一个 JSON。上海算例的参数（24 座、43 座、954 回）是从公开容量与出线数反推的，明确标注了反推口径，可被证伪。

## 规范校核

内置 19 条规则（`R01a`~`R19`），覆盖容载比、负荷密度、短路开断、供电半径、单位投资、单站造价、配变容量，每条带上限下限与条文出处：

- 220kV 容载比 1.5~2.0（`GB/T 50293—2014`）
- 110kV 容载比 1.9~2.1（35~110kV 档 7%~12%）
- 10kV 母线并列 ≤20 kA（`DL/T 599—2025`，原 2016 版已废止）
- 单站造价 36~63 万元/MVA（4 个核准工程样本）
- 配电室配变 ≤800 kVA、箱变 ≤630 kVA（`DL/T 5729—2023`，原 2016 版已废止）

依据对照现行版本核过一遍：19 条里 9 条原引的两本行标（DL/T 5729—2016、DL/T 599—2016）已分别于 2024-06-28、2026-03-28 废止，现按 2023 / 2025 版编号引用、限值沿用旧版；R03/R04/R05/R09/R12/R13/R18/R19 的依据本就是项目口径、设备制造水平或样本统计，已在规则库里如实标注。

另设八关校核：一次变更要同时过容载比、短路、N-1、通道、电压、无功、保护七关，任一关不过如实标红。

```
$ python -m citygrid check -c citygrid/examples/shanghai_shibei.json
R01a 220kV 容载比 2.014  上限 2.0     ✗ 超 0.014
R02  110kV 容载比 1.880  下限 1.9     ✗ 差 0.020
R04  220kV 母线短路 75.3 kA  ≤40      ✗
...
9 项通过 / 8 项不通过
```

三条辅助命令都不进计算链，只把「说清楚」这件事做掉：

```bash
$ python -m citygrid explain -c 算例.json          # 校核结果 → 三段式人话，数字可审计
$ python -m citygrid spec -i 阈值.txt -c 算例.json  # 项目专用限值，改前改后实跑对比
$ python -m citygrid spec -i 阈值.txt -c 算例.json --sheet 确认单.md  # 出带签字栏的确认单
$ python -m citygrid probe -i 客户来表.xlsx        # 脏表体检：列映射 + 待确认清单
$ python -m citygrid ask "变压器阻抗校正"           # 本地检索，只给原文与出处
$ python -m citygrid reply -c 算例.json --lang en   # 给客户的邮件草稿，数字可审计
$ python -m citygrid job -i 客户文件夹 -o delivery   # 一件活跑完：四份产出 + 交付清单 + QC 自检
```

`spec` 的效果举例：把 `r220_max2` 从 2.0 放到 2.1，R01a 由不通过变通过（限值 1.7~2.1），
其余结论不动——有依据、有翻转，而不是一句"应该能过"。

## 测试

```bash
pip install pytest
python -m pytest citygrid/tests -q
# 335 passed
```

31 个测试文件覆盖计算层（负荷、布点、短路、可靠性、投资）与校验层（规则、八关）。测试锁的是数字，不是「能跑」。

对外发布的数字有两道闸，都是脚本，不靠人记：

```bash
python3 scripts/sync_counts.py                    # 本仓库 8 个文件 → 等于 pytest 实际条数
GITHUB_TOKEN=... python3 scripts/check_published.py  # About + 站点四个位置 + 7 个页面查旧数
```

`check_published.py` 分两段：前四个检查比对「写着的数 = 实际数」；后一段是过期数字守卫，扫站点 7 个对外页面（首页、英文页、链接页、中英简历、中英报价页），凡是出现 274 / 233 / 332 / 333 或旧版本号就算不一致——它不问这个数对不对，只问旧数还在不在页面上。274 曾在站点上活了三个月，因为没有任何东西去读它。

还有一段是死文件检测（`--orphans`）：从首页和两个报价页出发做可达性遍历，谁都没链接、但 URL 还能打开的页面会被列出来。这类文件最难发现——search 能搜到、翻历史能找到，里面是三个月前的数字，改版时没人会想起来改它。故意不链的（简历 HTML 源、对外发送用的链接页）写在 `ALLOWED_UNLINKED` 里，必须带一句理由；没写理由又走不到的，就是要删的。

## 性能

同一套代码在三台机器上跑通：

| 任务 | 4 核云主机 | 笔记本（Windows） | 笔记本 + RTX 5060 |
|---|---|---|---|
| 全套出图（6 张 A2 + 报告） | 5.9 s | 16.6 s（含首次字体缓存） | — |
| 容载比抽样 1000 万次 | 2.05 s | — | **0.041 s**（49.5×） |

GPU 那 49.5 倍有前提：随机数生成、计算、分位统计全部在显存里完成，只回传标量。如果按直觉写成「CPU 生成随机数 → 搬到显存算」，加速比只有 0.99×——PCIe 传输比计算贵一个数量级。完整复盘见 `docs/GPU-acceleration.md`。

## 目录

```
citygrid/
├── gen.py            # City：负荷、站数、容量、投资的主流程
├── dist.py           # 10kV 配网：出线、无功、接地、终端
├── siting.py         # 站址布点与供电半径
├── check.py          # 19 条规范校核
├── gates.py          # 八关联合校核
├── reliability.py    # 可靠性指标与提升措施边际收益
├── prot.py           # 保护定值参数化
├── geo.py            # 地理接线图布点算法
├── drawlib.py        # 图纸绘制
├── cli.py            # 18 个子命令
├── rules.json        # 规则限值
├── examples/         # 18 个算例
└── tests/            # 335 项测试
```

## 已知边界

写出来是为了让人知道哪里不能信：

1. **66kV 不覆盖**。东北、西北部分电网用 66kV，本工具只做 220/110/35/10/0.4kV。
2. **每站供荷不能按密度插值**。实测「单站供荷 × 密度」相关性只有 R²=0.63，必须逐站给参数。
3. **220kV 容载比有死区**。319 MW 附近落在 315.8~333.3 MW 区间，两座 2×180 偏紧、三座 2×180 偏松，加站也解决不了。
4. **上海算例的 43 座是反推的**，不是现状网架实测值。
5. **容载比不是单点数，是分布**。1000 万次抽样显示，220kV 容载比呈三峰（对应三个站型档位），落在合规区 1.9~2.0 的概率只有 13%。
6. **N-1 最小站数与容载比上限常常互斥，解法在站型不在站数**。呈贡 72 km²、564 MW：按 N-1 算需 4 座 2×180（1,440 MVA），容载比 2.55 超上限；改成 2 座 3×180（1,080 MVA），容载比 1.91 合规、投资少 4.4 亿，代价是站级 N-1 缺 24 MW。工具把三个方案和各自代价摆出来，不替你选。
7. **站级 N-1 的风险往高压层集中，只看容载比会误判**。同一套算式下沉两层：110kV 侧上海 43 座站备用率 1.74、新城 7 座 1.79、呈贡 12 座 1.85、县域 3 座 1.15——站一多，掉一座只损几个百分点，天然分散；220kV 侧 4 座 2×180 是 1.82，减到 2 座 3×180 就掉到 0.91。所以「上海 110kV 容载比差 0.020」不必紧张（R19 还有 1.74），而「呈贡 220kV 容载比 1.91 过线」却是真缺 24 MW。容载比只回答总量够不够，站级 N-1 才回答掉一座站扛不扛得住，两个问题分开看。
8. **规范会换版，工具不自动跟**。19 条规则里有 9 条原引 DL/T 5729—2016 与 DL/T 599—2016，这两版已分别于 2024-06-28、2026-03-28 废止（替代版为 2023 / 2025，其中 DL/T 599 名称改为《中压配电网改造技术导则》）。限值沿用旧版、按新编号引用，新版条文号未逐条核对——报审前必须按现行版本复核一遍，这一步工具替不了人。

![容载比风险分布](docs/screenshots/容载比风险分布.png)

*负荷 ±8%、站型加权抽样 1000 万次。三座峰的中心 1.51 / 2.01 / 3.02 正是三档站型的确定性结果——换档就跳 0.5，不是负荷在抖。*

## 修改它

```bash
python -m pytest citygrid/tests -q      # 改完先跑测试，220 项约 7 秒
python -m citygrid build -c citygrid/examples/newtown_60km2.json -o out   # 再出一遍图看版式
```

规则限值在 `citygrid/rules.json`，改限值不用碰代码。新增算例只需在 `examples/` 放一个 JSON，字段参照 `newtown_60km2.json`。

## 关于提交历史

首个提交就是 103 个文件的快照，不是按天长出来的。工具先在本地写通，写完才想起来建仓库，所以 git 历史里没有"怎么走到这一步"，只有"走到了"。

这说明一件事：**光看 commit 判断不出这堆代码可不可信**。能判断的只有测试和实跑——335 项测试、四个尺度的算例、三次真机实测、CI 三个版本。代码可以怀疑，跑一遍就不用怀疑。

也正是因为这个，CI 第一次跑就抓出了两个真 bug：一个 f-string 语法只有 3.12 认，另一个字体回退在新版 matplotlib 会抛异常。写了"支持 3.9+"却从没在 3.9 上跑过，这种话只有机器能替我拆穿。

## 许可

MIT，见 `LICENSE`。
