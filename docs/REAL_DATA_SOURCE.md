# 真实行情与新闻接入说明（V1/V2）

本文件记录阶段三 V1 对真实行情数据源的核验结果、接入方式、缓存策略、失败行为和已知限制。

## 1. 选定数据源

V1 主源为**新浪公开 A 股行情接口**，`source="sina"`，无需 API Key。

| 能力 | 上游 | 本项目的使用方式 |
| --- | --- | --- |
| 实时报价 | `hq.sinajs.cn/list=...`（GB18030，需要 Referer） | 报价、涨跌、开高低、成交量、行情日/时间 |
| 日线 | `quotes.sina.cn/.../getKLineData?scale=240` | 日 K、成交量、均线和技术指标 |
| 30 分钟线 | `quotes.sina.cn/.../getKLineData?scale=30` | 30m K 线；可返回 1000+ 根 |
| 搜索 | `suggest3.sinajs.cn/suggest/type=11&key=...`（GB18030） | 按代码或名称搜索 SH/SZ A 股与指数 |

### 1.1 覆盖范围

- 支持 `SH` / `SZ` 的 A 股代码和指数（搜索只保留新浪 `type=11` 的股票/指数结果）。
- 支持 `SH600519`、`SZ000001`、`600519.SH`、纯六位代码等写法；纯六位代码按前缀推断（6/9 → SH，0/2/3 → SZ）。
- 纯数字 `000001` 存在沪市指数与深市股票歧义，页面快捷入口使用带前缀代码；检索结果也会同时返回两种市场。
- 不包含北交所、港股、美股、基金/ETF、债券等；未知代码返回 404 或 503，不会伪装成真实行情。

### 1.2 延迟、额度和许可

- **延迟**：报价是新浪页面的最新快照（收盘后可能仍是当日最后成交/收盘数据），K 线是新浪返回的日线/30m 数据；本项目不是券商实时行情，不承诺逐笔、盘口或交易级延迟。
- **额度**：公开网页接口没有提供面向本项目的正式配额协议；可能限流、改字段或临时不可用。实现上依赖缓存和重试，不能当作有 SLA 的商用行情源。
- **许可**：仅用于课程演示与学习，不用于商业分发或投资建议；行情数据来自新浪财经公开页面。对外展示应保留“数据来源：新浪”的标识，不批量转售或长期归档原始数据。
- **密钥**：V1 不使用 Tushare token，也不要求任何环境密钥；仓库中不放行情凭证。

### 1.3 不复权口径

当前 K 线来自新浪 `getKLineData`，为不复权（raw）口径；技术指标基于该序列计算。若后续需要前复权/后复权研究，应增加独立 provider 或在数据层做复权，不要在同一列中混用口径。

## 2. 数据源选型记录（2026-12-15）

在接入前分别从本机和课程服务器做了真实请求探测：

- 新浪：报价、日线、30m、搜索均可返回；服务器侧也已确认可用。
- 腾讯：报价和日线可用，30m 接口最多约 500 根（超过请求会降为 320 根），不足以支持完整 6M 30m；保留为后续 provider 候选。
- 东方财富（AkShare `stock_zh_a_hist` 等常用上游）：本次探测中多次出现 TLS 断连/间歇性失败，不适合作为 V1 唯一主链路。
- **AkShare / Tushare**：V1 没有引入这两个依赖。AkShare 在本环境未安装；为了避免给 Web 运行环境增加重依赖，并绕开不稳定上游，V1 实现了很薄的 `httpx` provider。`app/market/` 的 provider 接口仍可替换为 AkShare/Tushare 实现；如果后续要正式使用，需要重新核验其接口稳定性和依赖体积。

## 3. 代码结构

```text
app/market/sina.py      新浪适配器：search / quote / history / parse
app/market/service.py    真相源 + 缓存 + 锁 + 重试后回退
app/market/cache.py      SQLite 缓存层
app/indicators.py        MA / MACD / RSI / BOLL / 成交量均线
app/market_data.py       领域对象、代码归一化、Mock 回退与 30m 模拟
app/main.py              接口、来源元数据和 X-Data-Source
```

缓存数据库：`data/market_cache.sqlite`（运行时创建，`.gitignore` 已忽略 `data/*.sqlite`）。缓存键包含 provider、标的、周期、范围；同一缓存键的并发请求由应用内锁合并为一个上游请求。

## 4. 响应契约

- 所有行情响应包含 `source` 与 `is_mock`；真实源为 `source="sina", is_mock=false`；回退 mock 时为 `source="mock", is_mock=true`。
- 行情和历史/指标响应还包含 `cached`（是否来自缓存）、`stale`（是否为过期缓存回退）和 `fetched_at`（抓取时间，+08:00）。
- 历史/指标响应包含 `period`（`1d`/`30m`）和 `as_of`（最后一根 K 线时间）。
- `X-Data-Source` 响应头与响应体的 `source` 一致。
- `/api/v1/stocks/{symbol}/history` 保留原 URL 和字段，新增 `period` 查询参数；`/api/v1/stocks/{symbol}/indicators` 是新增接口。

## 5. 缓存、限频与失败行为

| 数据 | TTL | 失败行为 |
| --- | --- | --- |
| 报价 | 15 秒 | 先重试一次；仍失败则用过期缓存并标 `stale`，无缓存时回退 mock |
| 日线 | 5 分钟 | 先重试一次；仍失败则用过期缓存，无缓存时回退 mock |
| 30 分钟线 | 2 分钟 | 同样先过期缓存、再 mock |
| 搜索 | 1 小时 | 上游失败回退 mock 搜索 |

- 上游单次请求失败后会短暂退避并重试一次；不进行无限重试。
- 任何回退到 mock 的响应都把 `is_mock` 设为 `true`，页面显示“模拟行情 / DEMO”；使用过期真实缓存时保留 `source="sina"`，但 `stale=true` 且页面标注“过期缓存”。
- 健康检查使用 `SH000001` 的同一行情服务，因此健康检查、报价和页面来源在正常/回退路径上保持一致。
- 每只股票的行情请求使用本地缓存，避免页面加载时反复打满上游；启动时对照板只取前 4 个快捷标的，减少首批请求量。

## 6. 怎样验证

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试包含：

- 真实新浪响应 fixture 解析（报价、日线、30m、搜索）；
- 代码归一化、指标数值与前导空值；
- 缓存命中、过期缓存回退、mock 回退；
- `/history`、`/indicators`、`/health` 接口及 `X-Data-Source`。
- V2：短区间指标上下文、新闻情绪/事件/证据、`before`/`since` 时间过滤和自动报告。

手工验证时设置 `MARKET_PROVIDER=mock` 可以强制模拟回退，用于确认页面的来源标识和“模拟行情 / DEMO”没有残留。

## 7. 后续增强

- 增加前复权/后复权 provider（腾讯日线支持前复权，可作为日线 qfq 候选）；
- 若课程环境允许安装 AkShare，可在保留现有 provider 接口的前提下增加 `AkshareMarketAdapter`；
- P2/P4 的规则新闻情绪、时间对齐与自动报告已在 V2 增量实现（见 [V2_PLAN.md](V2_PLAN.md)）；KiT 已有一个 300260.SZ 的样本外历史案例并可对齐该 decision_time，实时 KiT、1m/5m 分时周期和服务自启仍未完成。

## 8. V2 增量口径

- **指标上下文**：`/indicators` 对 1d 的 1M/3M 请求使用 6M 日线上下文计算 MA60/MACD/RSI/BOLL，再裁回请求区间；`/history` 仍严格返回请求范围。不能把上下文回看理解成修改了请求区间或把未来数据混入。
- **新闻窗口**：新闻只使用 `published_at ≤ decision_time` 且落在 `window_hours` 内的记录；`/api/intel` 可用 `before`/`since` 复现同一过滤。规则情绪是确定性基线，不是投资结论。
- **KiT 与报告**：报告接口返回 JSON 和 Markdown。KiT 保留 `300260.SZ / 2026-01-26` 样本内案例，并新增 `300260.SZ / 2026-12-08 15:00` 样本外案例（新浪 30m、640 根历史、40 根预测、K=16）；只有 symbol/period/decision_time 同时匹配时才把 KiT 指标纳入联合判断，否则明确写“未参与结论”，不把固定案例的数字混入当前标的结论。JSON 不暴露真实未来 OHLCV/实际收益；实际未来只用于离线验证，不进入报告。
- **对齐时间线**：`/alignment` 返回同一 decision_time 下的全部新闻/公告行，`included` 与 `reason` 明确区分纳入、早于窗口和晚于决策时刻；`sentiment_series` 给出按日情绪序列；`market_series` 给出 decision_time 截断后的近 60 个交易日收盘价和当日纳入新闻事件；新闻发布日涨跌和关联图只作新闻—盘面关联背景，不进入结论。`as_of` 分开标出 market/news/kit，便于核对三侧时间点。
- **边界**：本文件只覆盖真实行情、新闻和报告的数据口径；KiT 模型、权重和训练数据许可见其各自官方仓库/模型卡。
