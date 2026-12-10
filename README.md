---
title: 纸带
emoji: 📈
colorFrom: gray
colorTo: yellow
sdk: gradio
sdk_version: 5.49.1
app_file: tape.py
short_description: 输入股票代码，查看模拟报价和预测
---

# 纸带 · 模拟行情终端

课程演示用的行情查询网页。浏览器输入股票代码，FastAPI 返回固定的模拟报价和日 K，页面展示名称、涨跌和走势。当前没有接入真实行情，也不调用外部模型接口。

同一代码重复查询，价格和 K 线不会变化。数据截止到固定交易日 **2026-12-01**。页面上的“模拟行情 / DEMO”表示这些数字不能当作实时行情。

## 本地启动

需要 Python 3.12。在仓库根目录执行：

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

## 演示标的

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

代码带市场前缀。`SH000001` 是上证指数，`SZ000001` 是平安银行。未内置的代码返回 404，并列出上表。

## API

| 请求 | 说明 |
| --- | --- |
| `GET /api/v1/health` | 服务状态，`source` 为 `mock` |
| `GET /api/v1/stocks/search?q=` | 按代码或名称搜索，空查询返回全部演示标的 |
| `GET /api/v1/stocks/{symbol}/quote` | 报价、涨跌额、涨跌幅、开高低和成交量 |
| `GET /api/v1/stocks/{symbol}/history?range=1M` | 日 K，`range` 接受 `1M`、`3M`、`6M` |
| `GET /api/v1/stocks/{symbol}/prediction` | 下一交易日的规则预测。`summary` 是完整说明，`target_date` 是预测交易日 |

历史点按时间升序，字段为 `time`、`open`、`high`、`low`、`close`、`volume`。报价的最新价等于该标的日 K 最后一根的收盘价。预测使用其中近 3 个月的收盘价，不另生成价格。响应都包含 `source: "mock"` 和 `is_mock: true`。

示例：

```text
curl http://127.0.0.1:8000/api/v1/stocks/SH600519/quote
curl "http://127.0.0.1:8000/api/v1/stocks/SH600519/history?range=6M"
curl http://127.0.0.1:8000/api/v1/stocks/SH600519/prediction
```

## 部署

线上空间：<https://huggingface.co/spaces/Mrianda/stock-quote-demo>。构建完成后页面在 <https://mrianda-stock-quote-demo.hf.space>。

应用是单体服务：FastAPI 同时提供页面和 JSON，浏览器与接口同源。Space 使用 `tape.py` 启动同一套页面。

Render 可用仓库里的 `render.yaml`。构建命令：

```text
pip install -r requirements.txt
```

启动命令：

```text
python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

Docker 镜像监听 `PORT`，未设置时使用 `7860`。

真实行情尚未接入。接入前要满足的许可、额度、延迟和密钥要求写在 [docs/REAL_DATA_SOURCE.md](docs/REAL_DATA_SOURCE.md)。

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
| `GET /api/intel?query=600519&source=all&sort=hot&scope=all` | `source` 按来源过滤，`scope` 支持 `all`、`stock`、`industry`、`market`、`unknown`。`sort` 支持 `time` 或 `hot`。`items` 是报道，`events` 给出每个事件的主报道及全部可见出处 ID。 |

### 本地回归验证

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

本地测试使用保存的真实新闻响应验证清洗、排序和重复入库，并用人工构造的成对案例检查换标题转载、同题不同出处、不同金额更新与跨日重发。
提交主页时，请用另一台设备打开已部署版本，分别在线查询 600519 与 000001，再保留同一条真实新闻的清洗前后对比图。

## 目录

```text
app/main.py            页面、API 和应用入口
app/market_data.py     模拟行情适配器和固定演示数据
app/intel/             场外信息抓取、清洗、SQLite
app/static/            行情页面、样式和图表
adapter.py             命令行抓取检查点
docs/REAL_DATA_SOURCE.md
```
