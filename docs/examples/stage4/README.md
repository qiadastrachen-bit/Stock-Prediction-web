# 阶段四示例：场内外综合分析报告

这里的 Markdown / JSON 均由阶段四融合接口的同一套代码自动生成（`app/fusion/service.py`），没有手工改写正文。生成时使用真实新浪行情/日线和本地已入库的真实新闻；`decision_time` 之后的数据全部截断。

线上部署：`http://bupt.ibyteai.com:22949/`（2026-12-24 更新为阶段四 V3）；主报告对应的动态接口为 `/api/v1/stocks/SH600519/fusion?period=1d&range=3M&window_hours=96&decision_time=2026-12-15%2015%3A00`。

![场内外融合研判界面（SH600519 · 2026-12-15 15:00）](fusion_ui.png)

| 案例 | 参数 | 关键结果 | 用途 |
| --- | --- | --- | --- |
| [SH600519 · 2026-12-15 15:00](20261215_SH600519_场内外综合分析.md) | `1d / 3M / window_hours=96` | 文本 10 条、加权情绪 +0.31、盘面 +0.44、上涨概率 71.2%、情景“同向偏多” | 主交付：分红事件密集、文本与盘面同向 |
| [SZ300260 · 2026-12-08 15:00](20261208_SZ300260_场内外综合分析.md) | `30m / 1M / window_hours=72` | 新闻中性、KiT 样本外对齐、KiT 权重 25%、上涨概率 55.9% | 补充：展示 KiT 对齐分支与事件研究显著异动 |

对应 JSON 保留完整数值、节点/边、特征贡献和 ML 指标，便于复核。

## 生成命令

在 `Stock-Prediction-web` 根目录执行（真实源；不调用 LLM）：

```powershell
$env:MARKET_PROVIDER="sina"
$env:LLM_ENABLED="0"
.\.venv\Scripts\python.exe scripts\generate_fusion_report.py `
  --symbol SH600519 --decision-time "2026-12-15 15:00" --window-hours 96 `
  --period 1d --range 3M --output docs/examples/stage4 --no-llm

.\.venv\Scripts\python.exe scripts\generate_fusion_report.py `
  --symbol SZ300260 --decision-time "2026-12-08 15:00" --window-hours 72 `
  --period 30m --range 1M --output docs/examples/stage4 --no-llm
```

对应接口：

```text
GET /api/v1/stocks/SH600519/fusion?period=1d&range=3M&window_hours=96&decision_time=2026-12-15%2015%3A00
GET /api/v1/stocks/SZ300260/fusion?period=30m&range=1M&window_hours=72&decision_time=2026-12-08%2015%3A00
```

## 阅读重点

- 第 2 节：decision_time 对齐规则、纳入/剔除新闻和防未来示例。
- 第 3 节：加权情绪、事件类型与原文证据。
- 第 5 节：融合公式、权重、逐因子贡献、为什么这样加权；这是本阶段的核心解释。
- 第 6 节：ML 对照的滚动指标；本次 AUC 未超过 0.55，因此报告明确标注不参与结论。
- 第 7 节：多头/空头/裁判；默认规则证据版，配置 LLM 后可切换。
- 第 8 节：事件研究映射、异常收益和关联判断；明确“关联非因果”。

## 限制

- 文本只覆盖本地已入库新闻/公告；ML 样本只有单只股票近 6 个月，结果不应外推。
- KiT 只在 `symbol / period / decision_time` 同时对齐时参与。
- 日线为不复权数据；事件研究不能排除其他未观测因素。
- 报告是课程项目输出，不构成投资建议。
