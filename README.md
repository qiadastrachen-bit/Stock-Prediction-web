---
title: 纸带
emoji: 📈
colorFrom: gray
colorTo: yellow
sdk: gradio
sdk_version: 5.49.1
app_file: tape.py
short_description: 查看 A 股真实行情、技术指标、新闻情绪与自动研判报告
---

# 纸带 · A 股行情研判终端

课程演示用的 A 股行情与研判终端。FastAPI 后端默认从新浪公开行情接口读取真实 A 股/指数报价、日线与 30 分钟 K 线，并由后端计算 MA、MACD、RSI、BOLL 等指标；页面提供交互式 K 线/成交量看板、周期与指标切换、规则版新闻情绪/事件/证据、截至 decision_time 的自动研判报告，以及阶段四的场内外融合研判（文本量化 + 同期盘面 + 涨跌概率 + 多空辩论 + 事件—异动关联图谱），同时保留阶段二的场外信息和 KiT 固定案例。

> **阶段三 V2（审核整改）**：在 V1 真实行情+指标之上，修复 1d/1M 指标窗口，新增规则版 P2 新闻情绪/事件/证据和 P4 自动研判报告（decision_time 对齐、防未来新闻）。KiT 在固定样本内案例之外，新增 `300260.SZ / 2026-12-08 15:00` 样本外预计算案例；报告可在该 decision_time 对齐行情、新闻与 KiT。普通实时 KiT 仍未运行；22949 已切换为用户级 systemd + linger 自启（2026-12-15 授权后启用）。旧阶段二版本可通过 GitHub 提交 `d93d0ed0b48129e11697786da0dde59b88c8e3b1` 回滚。

> **阶段四 V3（场内外融合）**：新增 `app/fusion/` 与 `GET /api/v1/stocks/{symbol}/fusion`，把回看窗口内的场外文本（加权情绪、利好/利空事件、原文证据）与 decision_time 之前已完成的日线盘面（收益、均线、MACD、RSI、量比、波动率）对齐，输出可解释融合分、下一交易日上涨概率、特征贡献、多空分析师辩论和事件研究关联图谱；另用纯 Python 逻辑回归做“仅盘面 vs 盘面+文本”的滚动对照。文本侧沿用阶段二规则情绪，LLM 仅作为可选辩论增强（配置 `LLM_API_KEY` 时启用，失败自动回退规则版）。示例报告见 [docs/examples/stage4/README.md](docs/examples/stage4/README.md)。V3 已于 2026-12-24 部署到 22949，62 项测试通过。

真实行情不可用（或显式设置 `MARKET_PROVIDER=mock`）时，接口和页面会明确回退为“模拟行情 / DEMO”，不会只用真实源标签展示模拟数字。数据源、缓存和回退约束见 [docs/REAL_DATA_SOURCE.md](docs/REAL_DATA_SOURCE.md)。

## 本地启动

需要 Python 3.12+。在仓库根目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

macOS / Linux：

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

打开 [http://127.0.0.1:8000](http://127.0.0.1:8000)。接口文档在 [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)。

默认使用真实源 `sina`；离线演示时可以把 `MARKET_PROVIDER` 设为 `mock`（Windows PowerShell 用 `$env:MARKET_PROVIDER="mock"`，Unix 用 `MARKET_PROVIDER=mock ...`）。真实源请求失败时先尝试行情缓存，仍不可用才回退 mock。

## 快捷标的

| 代码 | 名称 |
| --- | --- |
| SH000001 | 上证指数 |
| SZ399001 | 深证成指 |
| SZ399006 | 创业板指 |
| SH000300 | 沪深300 |
| SH600519 | 贵州茅台 |
| SZ000858 | 五粮液 |
| SH601318 | 中国平安 |
| SZ000001 | 平安银行 |
| SZ300260 | 新莱应材 |

启动时的快捷入口/对照板使用上表 9 个标的（`SZ300260` 为 KiT 样本外案例对应标的）。真实源下搜索框可以按代码或名称查询其他 SH/SZ A 股与指数；纯六位代码按常见前缀推断，`000001` 这类同时存在沪市指数和深市股票的代码建议使用带市场前缀的写法。

## API

| 请求 | 说明 |
| --- | --- |
| `GET /api/v1/health` | 服务状态，`source` 为 `sina` 或回退后的 `mock`；`as_of` 为行情日 |
| `GET /api/v1/stocks/search?q=` | 按代码或名称搜索；空查询返回快捷标的 |
| `GET /api/v1/stocks/{symbol}/quote` | 报价、涨跌额、涨跌幅、开高低和成交量 |
| `GET /api/v1/stocks/{symbol}/history?range=1M&period=1d` | K 线；`period` 接受 `1d`/`30m`，`range` 接受 `1M`、`3M`、`6M` |
| `GET /api/v1/stocks/{symbol}/indicators?range=1M&period=1d` | 后端技术指标；与 K 线按时间一一对应 |
| `GET /api/v1/stocks/{symbol}/prediction` | 下一交易日的规则预测。`summary` 是完整说明，`target_date` 是预测交易日 |
| `GET /api/v1/stocks/{symbol}/report?period=1d&range=3M&window_hours=72` | 自动研判报告（JSON + `markdown`）：技术面、窗口内新闻情绪/证据、KiT 对齐状态和联合情景；可带 `decision_time=YYYY-MM-DD HH:MM` 做历史时点回看 |
| `GET /api/v1/stocks/{symbol}/alignment?period=1d&range=3M&window_hours=72` | 对齐时间线：新闻/公告的加入与剔除标记、情绪指数、技术面、KiT 状态、日线涨跌关联和近 60 日市场序列 |
| `GET /api/v1/stocks/{symbol}/fusion?period=1d&range=3M&window_hours=72` | 阶段四场内外融合研判（JSON + `markdown`）：文本量化、盘面特征、融合概率与贡献、多空辩论、事件—异动关联图谱和 ML 对照；支持 `decision_time` |
| `GET /api/v1/kit/demo?case=baseline` | KiT 固定案例只读预计算结果；`case=oos` 返回 `300260.SZ / 2026-12-08 15:00` 样本外案例 |

历史点按时间升序，字段为 `time`、`open`、`high`、`low`、`close`、`volume`；30 分钟线的 `time` 带时分。报价的最新价等于该标的当前周期最后一根的收盘价。响应包含 `source`、`is_mock`；行情响应另有 `cached`、`stale`、`fetched_at`，历史/指标响应还有 `period`、`as_of`。`X-Data-Source` 响应头与响应体来源一致。

示例：

```text
curl http://127.0.0.1:8000/api/v1/stocks/SH600519/quote
curl "http://127.0.0.1:8000/api/v1/stocks/SH600519/history?range=3M&period=1d"
curl "http://127.0.0.1:8000/api/v1/stocks/SH600519/history?range=1M&period=30m"
curl "http://127.0.0.1:8000/api/v1/stocks/SH600519/indicators?range=3M&period=1d"
curl http://127.0.0.1:8000/api/v1/stocks/SH600519/prediction
curl "http://127.0.0.1:8000/api/v1/stocks/SH600519/report?period=1d&range=3M&window_hours=72"
curl "http://127.0.0.1:8000/api/v1/stocks/SZ300260/report?period=30m&range=1M&window_hours=72&decision_time=2026-12-08%2015:00"
curl "http://127.0.0.1:8000/api/v1/stocks/SZ300260/alignment?period=30m&range=1M&window_hours=72&decision_time=2026-12-08%2015:00"
curl "http://127.0.0.1:8000/api/v1/kit/demo?case=oos"
```

## V1 真实行情与技术指标

- **数据源**：新浪公开 A 股行情接口（`source="sina"`，无需 API Key）。覆盖 SH/SZ A 股和指数，支持实时报价、日线、30 分钟 K 线、代码/名称搜索；日线/分钟线为不复权数据。
- **后端指标**：`MA5/10/20/60`、`MACD(12,26,9)`、`RSI14`、`BOLL(20,2)`、成交量 `MA5/MA20`。不足窗口的前导值返回 `null`；前端不自行计算指标，统一读取 `GET /api/v1/stocks/{symbol}/indicators`。
- **交互看板**：日线 / 30 分钟切换；1M/3M/6M 范围；K 线 / 收盘线；MA5、MA20 主图叠加；MACD、RSI 副图；BOLL 主图叠加。默认 3M 以覆盖 MACD/BOLL 的预热窗口。
- **缓存与回退**：行情写入 `data/market_cache.sqlite`，按来源/标的/周期/范围缓存并限制上游频率；同一缓存键的并发请求共用一个上游请求。上游失败先尝试过期缓存并标 `stale`，无可用的真实数据才回退 `mock`。页面和响应里的 `source`、`is_mock`、`cached`、`stale`、`X-Data-Source` 会明确说明当前口径。
- **范围边界**：V1 只覆盖 P1（真实行情 + 指标 + 看板）；P2 新闻情绪/事件、P4 融合对齐与自动报告仍未在 V1 实现。实施计划见 [docs/V1_PLAN.md](docs/V1_PLAN.md)。

## V2 审核整改（P2 + P4 报告）

本轮审核结论、整改映射和剩余待确认项见 [docs/V2_PLAN.md](docs/V2_PLAN.md)。

- **指标窗口修复**：`/indicators` 对 1d 的 1M/3M 区间使用 6M 日线上下文计算，再裁回请求区间；因此 `1d/1M` 也能得到 MA60 和 MACD，同时仍保留“窗口不足返回 null”的规则。`/history` 仍严格返回请求范围，不额外膨胀。
- **P2 新闻情绪/事件/证据**：新增 `app/intel/sentiment.py`，使用金融词典、否定/程度词和事件模板，输出 `sentiment_score`、`sentiment_label`、`sentiment_events`（利好/利空事件及原文证据）；`/api/intel` 同时返回 `sentiment_index`（样本数、偏多/偏空/中性报道数、正负事件数、方法版本）。页面新增情绪指数卡片、每条报道的情绪徽标、事件标签和可展开的原文证据。
- **P4 自动研判报告**：新增 `GET /api/v1/stocks/{symbol}/report`；`decision_time` 取最近报价时间，新闻只使用 `published_at ≤ decision_time` 且落在 `window_hours` 内的记录；报告输出 JSON 与 Markdown，结构包括标的/口径、行情与指标、新闻情绪与证据、KiT 状态、对齐与联合情景、结论/风险、方法与局限。页面新增“自动研判报告”区块和下载 Markdown 按钮；可用 `?report=1` 自动生成。
- **时间窗口**：`/api/intel` 支持 `before`、`since` 参数；报告使用同一套过滤，未来新闻不会进入当次结论。
- **KiT 样本外与多案例**：保留 `data/kit/demo.json`（`300260.SZ / 2026-01-26 15:00`，样本内）；新增 `data/kit/demo_oos.json`（`300260.SZ / 30m / 2026-12-08 15:00`，训练截止 `2026-03-09`，`in_sample=false`）。OOS 案例使用新浪 30m 最新 1056 根（2026-06-04 至 2026-12-15）作为数据，按同 checkpoint 官方脚本 GPU 复算；640 根历史、40 根预测、K=16。它是单一历史样本外案例，不是实时预测，也不能证明泛化准确率。页面可切换基线/OOS 案例；OOS 案例提供“查看该案例的对齐报告”链接。
- **对齐报告**：`GET /api/v1/stocks/SZ300260/report?period=30m&range=1M&decision_time=2026-12-08%2015:00&window_hours=72` 会使用同一 decision_time 的 OOS KiT、当时可见的新闻和技术指标；报告会标记 `KiT 已对齐`、`in_sample=false`，不使用未来实际 K 线/未来新闻。普通报告在无匹配 KiT 时仍标为“KiT 未对齐”，不会伪造。
- **对齐接口与时间线**：新增 `GET /api/v1/stocks/{symbol}/alignment`；返回 decision_time、回看窗口、新闻/公告全部行及 `included`/`reason`（纳入、早于窗口、晚于决策时刻）、情绪指数与历史按日序列、技术指标摘要、KiT 状态/指标、`as_of`、近 60 个交易日 `market_series`。页面新增“对齐时间线”区：新闻行显示情绪/事件、纳入/剔除原因，并提供“新闻发布当日涨跌”作为新闻—盘面关联背景；该涨跌不进入联合结论。历史报告链接也会把对齐时间线切到同一个 decision_time。
- **C 线：新闻—盘面关联图**：对齐区新增 Canvas 关联图，展示近 60 个交易日收盘价走势与回看窗口内纳入的新闻事件标记（利好红 / 利空绿 / 中性灰），支持悬浮查看日期、价格、涨跌和最多 3 条新闻标题；图形只使用 decision_time 之前可见的日线/事件，不进入报告结论。
- **阶段三情景样例**：保存了三份由部署服务生成的报告（[docs/examples/README.md](docs/examples/README.md)）：`SH600519 2026-12-15` 的“利好但盘面偏弱”、`SZ300260 2026-11-17` 的“利空但盘面偏强”、`SZ300260 2026-12-08` 的“新闻中性、KiT偏多”（OOS KiT 对齐）。前两份没有对齐 KiT，使用技术面分支；第三份使用样本外 KiT。
- **服务自启（已启用）**：2026-12-15 用户授权后，服务器已设置 `loginctl enable-linger s2024212949`（`Linger=yes`），并安装/启用/启动用户级 `stock-web.service`；`systemctl --user restart stock-web.service` 已验证。`scripts/start_server.sh` 保留为无 systemd 时的手动 fallback，发现 `stock-web.service` 已启用或活跃时会拒绝覆盖。
- **测试**：V2 阶段 50 项测试通过；阶段四新增 12 项后全量 62 项通过。V2 覆盖指标窗口、情绪/事件/证据、时间过滤、报告结构、KiT 多案例与对齐、对齐接口/纳入剔除、市场序列截断以及情景融合测试；原 V1 27 项测试保留。
- **验收与汇报**：目标版逐项验收、限制说明与 2–3 分钟汇报提纲见 [docs/阶段三_验收与汇报.md](docs/阶段三_验收与汇报.md)。

## 阶段四：场内外融合研判（V3）

阶段四把第 2 次的场外文本和第 3 次的盘面数据放到同一个 `decision_time` 下，输出“可解释的融合结论”，而不是把两套分数简单相加。接口与页面：

```text
GET /api/v1/stocks/{symbol}/fusion?period=1d&range=3M&window_hours=72&decision_time=YYYY-MM-DD HH:MM
页面：点击顶部“融合研判”，或 URL 加 ?fusion=1&decision_time=...
```

![场内外融合研判界面](docs/examples/stage4/fusion_ui.png)

### 1. 文本量化

- 沿用 `app/intel/sentiment.py` 的规则词典、否定/程度词与事件模板，得到每条新闻/公告的 `sentiment_score`、`sentiment_label`、利好/利空事件和原文证据。
- 融合层再做时间衰减（半衰期 48 小时）、来源权重（公告 1.15）、标题直接相关权重（1.2），得到加权情绪指数；按 `min(1, √(样本数/5))` 得到文本置信度。
- 同时输出事件类型计数、极性、平均置信度、事件极性平衡值和去重后的原文证据；`event_types` 可直接用于报告表格。
- 文本是否计入由样本数决定：窗口内没有样本时文本权重自动为 0，而不是把“没有新闻”当成“中性新闻”。

### 2. 盘面特征

- 只使用 `decision_time` 之前已经完成的日 K；默认取 6M 日线计算，输出 1/3/5/10/20 日收益、MA5/10/20/60、MACD(12,26,9)、RSI14、BOLL、量比、20 日波动率和 20 日最大回撤。
- 将趋势、动量、MACD、RSI、量价配合等 6 个因子转为 [-1, 1] 信号，按先验权重合成盘面技术分；原始值和信号同时返回，报告中可逐项复核。
- 以近端日收益的上涨频率作为概率基准 `base_rate`；基准只作为先验，不拿未来数据拟合。

### 3. 融合概率

```text
text_effective = text_score × text_confidence
fusion_score   = Σ weight_i × score_i
probability_up = sigmoid(logit(base_rate) + 1.8 × fusion_score)
```

- 无 KiT：文本 35% + 盘面 65%；KiT 对齐时：文本 30% + 盘面 45% + KiT 25%；文本无样本时文本权重为 0。
- 权重是**先验设定**，不是用未来收益反推的；文本噪声大、样本稀疏，所以权重低于连续可得的盘面数据。KiT 仅当 `symbol / period / decision_time` 同时匹配时参与。
- 输出 `probability_up`、`probability_down`、`direction`、`confidence_value/confidence_label`、情景标签和**逐因子贡献表**；贡献之和等于 `fusion_score`，方便核对。
- 情景标签沿用阶段三的规则矩阵（新闻情绪 × 盘面技术 / KiT），方向概率来自加权融合分；两者并存，用来解释“利好但盘面偏弱”这类背离。

### 4. 多空辩论与可选 LLM

- 规则版 `evidence-debate-v1`：多头/空头/裁判三张卡，只引用已经算出的文本证据、盘面信号、融合概率和风险标记；证据不足时明确写“证据不足”，不补造事实。
- 可选 LLM：配置 `LLM_API_KEY`（或 `DEEPSEEK_API_KEY` / `OPENAI_API_KEY`，可选 `LLM_BASE_URL`、`LLM_MODEL`，默认 OpenAI 兼容 `https://api.deepseek.com` / `deepseek-chat`）后自动调用 `chat/completions` 生成辩论，并由本地 `validate_debate` 校验字段；任何网络/格式异常都回退规则版。`LLM_ENABLED=0` 可强制关闭。
- 默认报告不依赖 LLM，也不依赖新的 Python 包；密钥不会写入响应或报告。

### 5. 事件—股价异动关联图谱

- 事件研究 `event-study-abnormal-return-v1`：`异常收益 = 个股当日涨跌幅 − 沪深300当日涨跌幅`；交易日 15:00 前发布的消息映射当日，15:00 后/非交易日发布映射下一交易日。
- 每个事件输出对应交易日、个股/基准涨跌、异常收益、CAR[0,1]、量比和“同向/反向/无显著异动”判断；按事件类型汇总，并输出图谱节点/边供前端 SVG 渲染。
- 报告明确标注“同期关联，不证明因果”；窗口内可能有其他未观测因素。

### 6. ML 融合对照

- `app/fusion/model.py` 用纯 Python 实现标准化 + L2 逻辑回归，做扩展窗口滚动评估（最少训练 40 条、每步 5 个交易日），比较“仅盘面 8 个特征”与“盘面 + 文本 3 个特征”。
- 输出准确率、AUC、Brier、决策日概率和标准化系数；同时给出“可用性”规则（滚动 AUC ≥ 0.55 且准确率不低于多数类基线）。
- 当前示例中 ML 滚动 AUC 低于 0.55，报告明确标注“不参与方向结论，仅作方法链路诊断”；主结论始终使用可解释融合概率。这是有意保留的诚实结果，不是隐藏失败。

### 7. 示例报告

- [SH600519 · 2026-12-15 15:00 · 窗口 96h · 日线](docs/examples/stage4/20261215_SH600519_场内外综合分析.md)：10 条新闻纳入、加权文本情绪 +0.31、盘面 +0.44、上涨概率 71.2%、情景“同向偏多”。
- [SZ300260 · 2026-12-08 15:00 · 30m · KiT 样本外对齐](docs/examples/stage4/20261208_SZ300260_场内外综合分析.md)：新闻中性、KiT 偏多，展示 KiT 25% 权重与对齐分支。
- 复现命令（在仓库根目录，使用真实源）：

```powershell
$env:MARKET_PROVIDER="sina"
$env:LLM_ENABLED="0"
.\.venv\Scripts\python.exe scripts/generate_fusion_report.py `
  --symbol SH600519 --decision-time "2026-12-15 15:00" --window-hours 96 `
  --period 1d --range 3M --output docs/examples/stage4 --no-llm
```

### 8. 测试与本阶段边界

- 阶段四新增 12 项测试，覆盖融合接口结构、防未来（历史 decision_time 后新闻剔除、文本权重归零）、无新闻仍可给盘面概率、KiT 分支、事件研究映射/异常收益、逻辑回归确定性与 AUC、LLM 失败回退与成功校验；全量 62 项测试通过。
- 边界：日线不复权；文本覆盖率受已入库新闻限制；ML 样本少且目前未超过基线；LLM 默认关闭；本阶段没有把实时 LLM 生成结果混入系统计算的数字。详细说明见 [docs/阶段四_场内外融合说明.md](docs/阶段四_场内外融合说明.md)。
- 交付范围：阶段四代码已推送到 GitHub `main`（功能提交 `2fb1bd0`，部署记录见后续提交），并已于 2026-12-24 部署到生产服务器 22949；部署前备份见服务器 `backup_stage3_20261224-032821.tar.gz`。部署时上传 `app/`、`scripts/`、`tests/`、`docs/`、`README.md` 和 `data/stock_intel.sqlite`，停止服务、解压、通过 62 项测试后重新启动 `stock-web.service`。

### 22949 重启自启（已启用）

当前 22949 由用户级 systemd 管理，`Linger=yes`，服务 unit 位于 `~/.config/systemd/user/stock-web.service`（仓库模板 `scripts/stock-web.service`）。这样即使没有 SSH 登录会话，用户级 systemd 也会在服务器启动时拉起服务；本次没有重启服务器，只验证了 linger/enable 和 service 重启。

```bash
systemctl --user status stock-web.service
systemctl --user restart stock-web.service
journalctl --user -u stock-web.service -n 50 --no-pager
```

## 部署

应用是单体服务：FastAPI 同时提供页面和 JSON，浏览器与接口同源。生产环境默认 `MARKET_PROVIDER=sina`；离线演示可设置 `MARKET_PROVIDER=mock`。

课程服务器当前部署见下文。原 Hugging Face 页面 <https://mrianda-stock-quote-demo.hf.space> 是阶段二历史版本，本次 V1/V2 均未更新该 Space；本次只更新 GitHub 仓库和课程服务器。

Render 可用仓库里的 `render.yaml`。构建命令：

```text
pip install -r requirements.txt
```

启动命令：

```text
python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

Docker 镜像监听 `PORT`，未设置时使用 `7860`。

真实源的数据口径、许可、延迟、限频、失败行为和代码架构写在 [docs/REAL_DATA_SOURCE.md](docs/REAL_DATA_SOURCE.md)。

## 场外信息（阶段二）

「场外信息」区支持输入股票代码或关键词，在线读取东方财富新闻摘要及巨潮资讯公告。公告有摘要时显示摘要，也可以通过标题打开公告原文。数据写入 SQLite。页面支持原始和清洗后文本切换、来源及影响范围筛选。默认优先展示标题直接相关的消息和标的公告，其次展示正文提及的消息。同等相关度下，优先展示最早报道时间落在最近 24 小时的事件。

在仓库根目录按上文启动服务。打开 http://127.0.0.1:8000 后，在「场外信息」输入 600519 或 000001，点击「立即抓取」。新闻源也可以用命令行检查。

```powershell
.\.venv\Scripts\python.exe -m app.intel.adapter 600519
```

### 事件与报道

相同股票、标题和日期的报道沿用唯一哈希。不同出处的链接和各自的原始、清洗后文本会被保留。
同一标的 72 小时内，如果两篇报道的摘要有充分的文本重合，且标题和摘要里的关键数字及状态相符，页面将它们合成一张事件卡片。
卡片优先展示与标的相关且内容较完整的报道，展开后可查看各篇出处和发布时间。新鲜度按库内最早一篇的发布时间计算。
影响范围通过标题线索和公告标的推断，证据不足时显示「范围待判」。

### 本地快照演示

```powershell
.\.venv\Scripts\python.exe -m app.intel.adapter 600519 --snapshot
```

随项目附带的 `samples/sample_raw.json` 保存了 15 条贵州茅台新闻搜索结果。来源为东方财富，记录的发布日期为 2026-11-30 至 2026-12-08。`raw_content` 保留响应里的原始摘要。清洗后可以看到电头、来源署名和多余空白已去除，例如「贵州茅台旗下进出口公司“换帅”」这条摘要在原始视图以「人民财讯12月8日电，」开头。

在页面输入 600519，勾选「使用本地快照（600519）」，点击两次「立即抓取」。从新库开始时，首次新增 15 条，第二次新增 0 条、跳过 15 条。在同一条新闻上切换「显示原始未清洗文本」，即可取原始和清洗后两张对比图。首页右上角有「场外信息」直达入口，也可直接打开 http://127.0.0.1:8000/?symbol=SH600519#intel 。SQLite 位于 `data/stock_intel.sqlite`，初次读取或入库时自动创建。

| 请求 | 说明 |
| --- | --- |
| `POST /api/intel/fetch` | JSON 请求体 `{"query":"600519"}`。返回 `fetched`、`inserted`、`skipped` 和 `mode`。传入 `"snapshot":true` 时读取本地快照。 |
| `GET /api/intel?query=600519&source=all&sort=hot&scope=all&before=&since=` | `source` 按来源过滤，`scope` 支持 `all`、`stock`、`industry`、`market`、`unknown`。`sort` 支持 `time` 或 `hot`。`items` 是报道，`events` 给出每个事件的主报道及全部可见出处 ID。V2 增加 `before`/`since` 时间过滤；每条报道带 `sentiment_score`、`sentiment_label`、`sentiment_events`，顶层带 `sentiment_index`。 |

### 本地回归验证

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

本地测试使用保存的真实新闻响应验证清洗、排序和重复入库，并用人工构造的成对案例检查换标题转载、同题不同出处、不同金额更新与跨日重发。
提交主页时，请用另一台设备打开已部署版本，分别在线查询 600519 与 000001，再保留同一条真实新闻的清洗前后对比图。

## KiT 预计算案例（基线 + 样本外）

- **基线固定案例**：`300260.SZ`，`30m`，决策/锚点时间 `2026-01-26 15:00`（`Asia/Shanghai`），`K=16` 条路径，`steps=32`，使用 `--per-case-seed`。
- **样本外案例**：`300260.SZ`，`30m`，决策/锚点时间 `2026-12-08 15:00`，`640` 根历史 + `40` 根预测，`K=16`、`steps=32`，`in_sample=false`（晚于训练截止 `2026-03-09`）。数据来自新浪 30m 最新 1056 根（2026-06-04 至 2026-12-15）。这是单一历史样本外案例，不是实时预测；官方推理的实际后续收益为 `-2.48%`，而预测中位为 `+4.47%`，方向相反，不能据此证明准确率，只用于验证“数据 → 推理 → 对齐报告”链路。
- **模型与元数据**：KiT-L 284M，A 股 `step_market_284M_train260410` bundle；checkpoint、`instruments.json` 和 `stats.json` 来自同一 bundle。该 checkpoint 的官方训练截止日为 2026-03-09，所以这个 2026-01-26 的锚点位于训练区间内。它用于验证推理和页面展示链路，不能作为样本外预测能力的证明。
- **数据**：基线来自 Hugging Face `Lucifer744/KiT_data_demo`（commit `61cd25711f3d519778b2b73fb86baccf71aa42e3`）；OOS 来自新浪 A 股 30m 公共接口，数据缓存为服务器 `/home/s2024212949/kit/data_oos`。两者共享同一 checkpoint、`instruments.json`、`stats.json` 和训练截止口径；OOS 的 `data.repository` 在 JSON 中标为 `sina_public_api`。
- **页面面板**：首页 `#kit` 区块展示 16 条预测收盘路径、锚点收盘、收益中位/均值、上涨路径占比、q05–q95、末端离散度/路径内波动等指标。面板可切换基线/样本外案例；基线显示“样本内”，OOS 显示“样本外”，并保留“固定案例 / 预计算 / 非实时 / 非阶段三最终版”口径。OOS 案例提供“查看该案例的对齐报告”链接。
- **接口**：`GET /api/v1/kit/demo?case=baseline` 只读 `data/kit/demo.json`，`?case=oos` 只读 `data/kit/demo_oos.json`；Web 运行时不依赖 torch。接口和页面都不混入官方推理产物中的真实未来 OHLCV 或实际收益字段。
- **来源与许可**：KiT 代码 <https://github.com/Luciferbobo/KiT>（AGPL-3.0，本地代码 commit `78c77f9bb44b7829162644966a2828c95c982d00`），模型 <https://huggingface.co/Lucifer744/KiT_model>，数据 <https://huggingface.co/datasets/Lucifer744/KiT_data_demo>。分发或部署时需要保留 AGPL-3.0 许可证与来源说明。

本地 CPU 备用生成命令（KiT 仓库根目录）：

```powershell
python eval/infer_for_pred.py --case "300260.SZ,30m,2026-01-26" `
  --data-root data `
  --ckpt ckpt/step_market_284M_train260410/step_market_284M_train260410.pt `
  --paths 16 --steps 32 --per-case-seed --device cpu `
  --out results/infer_for_pred_baseline_v0
```

把官方产物转成 Web 小 JSON 的命令（阶段三 Web 工程根目录，构建时使用带 numpy 的 Python）：

```powershell
python scripts/build_kit_demo.py `
  --run-dir ../KiT/results/infer_for_pred_baseline_v0 `
  --output data/kit/demo.json `
  --code 300260.SZ --scale 30m `
  --dataset-commit 61cd25711f3d519778b2b73fb86baccf71aa42e3 `
  --computed-on "local CPU (torch 2.12.0+cpu)"
```

当前部署的 `data/kit/demo.json` 来自服务器 GPU 复算；本地 CPU 产物保留作对照。服务器复算使用同一固定案例、同一 checkpoint 与元数据，输出到 `results/infer_for_pred_baseline_v0_server_gpu`，JSON 的 `computed_on`、`device`、`precision` 字段已同步更新。

样本外案例的服务器生成命令（KiT 仓库根目录；`data_oos` 为本次新浪近端 30m 数据根）：

```bash
CUDA_VISIBLE_DEVICES=0 python eval/infer_for_pred.py \
  --case "300260.SZ,30m,2026-12-08 15:00" \
  --data-root data_oos \
  --ckpt ckpt/step_market_284M_train260410/step_market_284M_train260410.pt \
  --paths 16 --steps 32 --per-case-seed --device cuda --precision bf16 \
  --out results/infer_for_pred_oos
```

再用 `scripts/build_kit_demo.py --run-dir kit/results/infer_for_pred_oos --output data/kit/demo_oos.json --kit-root kit --code 300260.SZ --scale 30m --dataset-repository sina_public_api --dataset-commit sina-2026-12-15 --computed-on=server_GPU_recent_Sina_30m` 转成 Web JSON。实际推理耗时约 64 秒。

## 服务器部署状态（2026-12-24 更新）

- 服务器 Web：`/home/s2024212949`，内部监听 22949；外部入口 `http://bupt.ibyteai.com:22949/`。当前服务器为**阶段四 V3**；2026-12-24 部署后服务器上 62 项测试通过，真实报价、日线/30m `/history`、1d/1M `/indicators`、`/report`、`/fusion`、`/alignment`、`/api/intel`（带情绪/证据）、基线/OOS KiT 案例、对齐报告和静态资源均返回 200。
- 阶段四部署验证：在服务器停止 `stock-web.service` 后解压 `stage4_deploy.tar.gz`，62 项测试通过后启动；`/api/v1/stocks/SH600519/fusion`（`decision_time=2026-12-15 15:00`、窗口 96h）返回 200，文本样本 10 条、加权情绪 +0.31、融合概率 70.9%（6M 窗口随日期滚动，与示例报告 71.2% 略有差异）；`SZ300260` 的 2026-12-08 KiT 对齐分支正常（KiT 权重 25%）；外部 `/health` 200，Playwright 打开页面无控制台错误。
- 数据：服务器 `data/stock_intel.sqlite` 已用本地更完整的快照更新为 90 条（600519 60 条、300260 30 条）；本地快照是服务器旧库（60 条）的严格超集，未删除服务器原有记录。部署前备份：`backup_stage3_20261224-032821.tar.gz`。
- 服务器 KiT GPU 环境：`/home/s2024212949/kit-venv`（Python 3.10.12、torch 2.5.1+cu121；检测到 2 张 RTX 2080 Ti），代码在 `/home/s2024212949/kit`（commit `78c77f9…`）；固定案例用 CUDA/bf16、K=16、steps=32 复算耗时 36.3s，输出到 `kit/results/infer_for_pred_baseline_v0_server_gpu`。OOS 案例用 CUDA/bf16、K=16、steps=32，数据根为 `kit/data_oos`（新浪 30m 1056 根），耗时约 64s，输出到 `kit/results/infer_for_pred_oos`；页面 API 读取 `data/kit/demo_oos.json`。
- 外部访问：`http://bupt.ibyteai.com:22949/?symbol=SH600519#intel`；阶段四入口 `http://bupt.ibyteai.com:22949/?symbol=SH600519&fusion=1&decision_time=2026-12-15%2015%3A00&range=3M&period=1d#fusion`。2026-12-15 由老师指定端口 22949；V3 已从本机验证真实行情、`/api/intel`、`/report`、`/fusion`、OOS KiT 案例，以及 `SZ300260` 在 `2026-12-08 15:00` 的对齐报告（`KiT 已对齐`、`in_sample=false`），外部访问验证通过。
- 当前只有一个 Uvicorn 进程（22949），由用户级 systemd unit `stock-web.service` 管理；`Linger=yes`，服务器启动后可按系统策略拉起。`scripts/start_server.sh` 保留为手动 fallback，发现 systemd 已启用时会拒绝覆盖。
- 只保留最新版：Web 代码（根目录）、Web `.venv`、KiT GPU 环境（`kit/`、`kit-venv/`）、数据和运行日志。旧的重复 `stage3` 目录、阶段二旧代码、`server.log` 备份、pip/Matplotlib/NVIDIA 缓存及空的 tunnel 下载目录已清理；本次仅保留阶段三回滚包 `backup_stage3_20261224-032821.tar.gz` 和部署包 `stage4_deploy.tar.gz`。
- GitHub 与历史地址：`https://github.com/qiadastrachen-bit/Stock-Prediction-web`；本仓库 `main` 保存阶段四 V3 的 Web 代码、融合模块、测试、真实行情 fixture、P2/P4 文档、阶段四示例报告、`data/kit/demo.json` 与 `demo_oos.json`，不包含 KiT 模型/权重、行情缓存或服务器专用运行文件。阶段四功能提交 `2fb1bd0`，回滚点 `c8721f8`；旧阶段二可从提交 `d93d0ed0b48129e11697786da0dde59b88c8e3b1` 回滚。原 Hugging Face 网页 `https://mrianda-stock-quote-demo.hf.space`，本次未修改该 Space。

## 目录

```text
app/main.py            页面、API 和应用入口
app/market_data.py     领域对象、模拟适配器与 30m 模拟回退
app/market/            新浪真实行情、SQLite 缓存与回退服务
app/indicators.py      MA/MACD/RSI/BOLL/成交量均线
app/intel/             场外信息抓取、清洗、SQLite
app/intel/sentiment.py 规则情绪、事件和原文证据
app/fusion/            阶段四融合：文本量化、盘面特征、融合概率、逻辑回归、事件研究、辩论、LLM 适配
app/kit/               KiT 预计算 JSON 的只读加载
app/report.py          时间对齐的自动研判报告
app/static/            行情页面、样式和图表
data/kit/demo.json     KiT 基线小 JSON（固定案例、预计算）
data/kit/demo_oos.json KiT 样本外小 JSON（300260.SZ / 2026-12-08）
scripts/build_kit_demo.py  从官方 npz/summary 生成 Web JSON
scripts/generate_fusion_report.py  生成阶段四 Markdown/JSON 场内外综合分析
tests/                 62 项回归测试；fixtures/ 保存真实新浪响应
adapter.py             命令行抓取检查点
docs/REAL_DATA_SOURCE.md
docs/V1_PLAN.md
docs/V2_PLAN.md
docs/examples/README.md
docs/阶段三_验收与汇报.md
```
