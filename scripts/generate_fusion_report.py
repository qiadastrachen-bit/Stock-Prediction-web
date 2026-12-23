"""阶段四：用系统同一套融合逻辑生成场内外综合分析报告。

示例：
    MARKET_PROVIDER=sina python scripts/generate_fusion_report.py \
      --symbol SH600519 --decision-time "2026-12-15 15:00" --window-hours 96 \
      --output docs/examples/stage4

脚本直接调用 app.fusion.service.build_fusion_report，与
GET /api/v1/stocks/{symbol}/fusion 使用同一份代码；不会使用 decision_time 之后的新闻或 K 线。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.fusion.service import build_fusion_report


def main() -> int:
    parser = argparse.ArgumentParser(description="生成个股场内外综合分析报告（Markdown + JSON）")
    parser.add_argument("--symbol", default="SH600519", help="带市场前缀的代码，例如 SH600519")
    parser.add_argument("--period", default="1d", choices=("1d", "30m"))
    parser.add_argument("--range", dest="range_key", default="3M", choices=("1M", "3M", "6M"))
    parser.add_argument("--window-hours", type=int, default=72, help="新闻回看窗口（1-720）")
    parser.add_argument("--decision-time", default=None, help="历史决策时刻 YYYY-MM-DD HH:MM")
    parser.add_argument("--no-llm", action="store_true", help="即使配置了密钥也不调用 LLM")
    parser.add_argument(
        "--output",
        default=str(ROOT / "docs" / "examples" / "stage4"),
        help="输出目录",
    )
    args = parser.parse_args()

    report = build_fusion_report(
        args.symbol,
        period=args.period,
        range_key=args.range_key,
        window_hours=args.window_hours,
        decision_time=args.decision_time,
        use_llm=not args.no_llm,
    )
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    stamp = str(report["decision_time"])[:10].replace("-", "")
    base = f"{stamp}_{report['symbol']}_场内外综合分析"
    markdown_path = output / f"{base}.md"
    json_path = output / f"{base}.json"
    markdown_path.write_text(report["markdown"], encoding="utf-8")
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        f"{report['symbol']} {report['decision_time']} · 融合结论 {report['fusion']['label']} · "
        f"上涨概率 {report['fusion']['probability_up']:.1%} · 文本样本 {report['text_features']['sample_count']} 条"
    )
    print(f"Markdown: {markdown_path}")
    print(f"JSON: {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
