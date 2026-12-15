# 阶段三示例报告

以下列出的三份报告均由部署在 22949 的服务通过 `GET /api/v1/stocks/{symbol}/report` 自动生成，使用的行情/新闻来自后端真实数据源或已入库的真实新闻。生成时间、数据源、决策时刻和免责声明均保留在各报告正文中。

| 案例 | 融合结果 | 用途 |
| --- | --- | --- |
| [SH600519 · 2026-12-15 · 30m · 窗口 168h](2026-12-15_SH600519_bullish_weak.md) | 利好但盘面偏弱 | 融合情景一：新闻偏多、技术面偏弱 |
| [SZ300260 · 2026-11-17 · 30m · 窗口 72h](2026-11-17_SZ300260_bearish_strong.md) | 利空但盘面偏强 | 融合情景二：新闻偏空、技术面偏强 |
| [SZ300260 · 2026-12-08 · 30m · 窗口 72h](2026-12-08_SZ300260_kit_aligned.md) | 新闻中性、KiT偏多 | KiT 样本外案例与历史时点对齐报告 |

前两份报告在可用的时间点上没有对齐的 KiT 案例，因此按规则使用“技术指标现状 × 新闻情绪”分支；第三份使用 `300260.SZ / 30m / 2026-12-08 15:00` 的样本外 KiT（`in_sample=false`），报告和 JSON 中都标记 `KiT 已对齐`。这三份文档是部署服务的真实输出快照，动态接口会随着已入库新闻和行情变化重新计算。

对应接口（当前部署地址以 README 为准）：

```text
http://bupt.ibyteai.com:22949/api/v1/stocks/SH600519/report?period=30m&range=1M&window_hours=168&decision_time=2026-12-15%2015:00
http://bupt.ibyteai.com:22949/api/v1/stocks/SZ300260/report?period=30m&range=1M&window_hours=72&decision_time=2026-11-17%2015:00
http://bupt.ibyteai.com:22949/api/v1/stocks/SZ300260/report?period=30m&range=1M&window_hours=72&decision_time=2026-12-08%2015:00
```

对齐表接口（同一 decision_time 的新闻纳入/剔除、情绪指数、技术面、KiT 与新闻发布日涨跌关联）为：

```text
GET /api/v1/stocks/{symbol}/alignment?period=1d|30m&range=1M|3M|6M&window_hours=72&decision_time=YYYY-MM-DD HH:MM
```

`alignment` 的新闻行包含 `included` 与 `reason`，`decision_time` 之后的新闻会被标为剔除；`daily_return_percent` 是该新闻发布日的日线涨跌，只用于“新闻—盘面关联”背景，不进入联合结论。
