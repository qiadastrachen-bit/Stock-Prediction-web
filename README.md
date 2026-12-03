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

线上空间：<https://huggingface.co/spaces/Mrianda/stock-quote-demo>。构建完成后页面在 <https://mrianada-stock-quote-demo.hf.space>。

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

## 目录

```text
app/main.py            页面、API 和应用入口
app/market_data.py     模拟行情适配器和固定演示数据
app/static/            行情页面、样式和图表
docs/REAL_DATA_SOURCE.md
```
