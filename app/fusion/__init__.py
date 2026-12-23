"""阶段四：场外文本情报与场内盘面数据的时间对齐融合研判。

模块划分：
- common.py  时间解析、交易日归属、基准/收益等公共工具
- text.py    文本量化特征（加权情绪、事件极性、按日特征）
- market.py  盘面特征（收益、均线、MACD、RSI、量比、波动率）
- model.py   纯 Python 逻辑回归（ML 融合对照与滚动评估）
- causal.py  事件研究：新闻事件与异常收益的关联图谱
- debate.py  多空分析师辩论（规则证据版）
- llm.py     可选的 OpenAI 兼容 LLM 适配
- service.py 组装 API 返回与 Markdown 报告
"""

METHOD_VERSION = "fusion-v1"
