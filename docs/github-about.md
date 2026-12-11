# GitHub 仓库描述（About 栏，≤350 字符）

> 这份文件里的数字由 `scripts/sync_counts.py` 同步，别手改。
> 改完还要记得同步 GitHub 上的 About 栏——API 里那份不会自己变。

## English（约 330 字符，可直接粘到 About）

Parametric urban grid planning: area + load density + transformer spec → substations, feeders, IEC 60909 short-circuit, cost estimate, A2 sheets. 20 code clauses with article references (19 apply per case), 329 tests, four signable deliverables. One JSON per city; every number reproducible.

## 中文（约 130 字）

城市电网规划参数化生成器：给面积、负荷密度、主变配置，出 220/110kV 站数容量、10kV 回数、短路与容载比校核、投资估算与图纸。20 条规范校核带条文出处（单算例适用 19 条），329 项测试，四份可签字的交付物，换城市只换一个 JSON。

## Topics（GitHub 上限 20 个，宁少勿滥）

```
power-systems
distribution-network
power-grid
substation
grid-planning
china-grid-codes
grid-code-compliance
parametric-design
iec60909
short-circuit
engineering-tools
python
pytest
```

## 一句话版（放 Twitter / 简历 / 私信开头）

一套代码，把城市电网规划从「Excel 加 CAD 手搓两周」压到「改一个 JSON 出一套成果」，而且每条结论能翻到条文原文。

## 三条不要写进 About 的话

- 不要写 "AI-powered"。这个项目的价值恰恰是不靠模型——规则可复现，模型只会让结论不可审。
- 不要写 "production-ready" / "commercial-grade"。没有客户、没有使用者，写了就是编的。
- 不要写客户名或项目名。没有授权，一个都不能写。
