#!/usr/bin/env python
"""Build the tiny Web JSON from an official ``eval/infer_for_pred.py`` run.

Only predicted closes and prediction timestamps are exposed to the Web app.
Actual future OHLCV from the official npz is deliberately not copied.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_KIT_ROOT = PROJECT_ROOT.parent / "KiT"
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "kit" / "demo.json"
SCHEMA_VERSION = "kit-baseline-demo-v1"
SHANGHAI = timezone(timedelta(hours=8))

CODE_REPOSITORY = "https://github.com/Luciferbobo/KiT"
MODEL_REPOSITORY = "https://huggingface.co/Lucifer744/KiT_model"
DATA_REPOSITORY = "https://huggingface.co/datasets/Lucifer744/KiT_data_demo"

# Facts from the Hugging Face model card for the two published bundles.
BUNDLES = {
    "step_market_284M.pt": {
        "bundle": "step_market_284M",
        "training_cutoff": "2025-12-31",
        "markets": ["cn_ashare", "us_equity", "crypto"],
    },
    "step_market_284M_train260410.pt": {
        "bundle": "step_market_284M_train260410",
        "training_cutoff": "2026-03-09",
        "markets": ["cn_ashare"],
    },
}


def _sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _repo_head(root: Path) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() or None


def _round(value: float, digits: int = 8) -> float:
    value = float(value)
    if not math.isfinite(value):
        raise SystemExit(f"metric is not finite: {value!r}")
    return round(value, digits)


def _timestamp(ts) -> str:
    return np.datetime_as_string(ts, unit="m").replace("T", " ")


def _select_summary_row(rows: list[dict[str, str]], code: str | None, scale: str | None):
    if code and scale:
        selected = [row for row in rows if row["code"] == code and row["scale"] == scale]
    elif code or scale:
        raise SystemExit("--code and --scale must be supplied together")
    else:
        selected = rows
    if len(selected) != 1:
        raise SystemExit(
            "select exactly one case with --code/--scale when the run contains several cases"
        )
    return selected[0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True, help="official infer_for_pred output directory")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--kit-root", type=Path, default=DEFAULT_KIT_ROOT)
    parser.add_argument("--code", help="stock code, e.g. 300260.SZ")
    parser.add_argument("--scale", help="timescale, e.g. 30m")
    parser.add_argument("--dataset-commit", default="unknown")
    parser.add_argument(
        "--dataset-repository",
        default=DATA_REPOSITORY,
        help="provenance of the parquet data (default: official HF demo dataset)",
    )
    parser.add_argument("--code-commit", help="KiT git commit; detected from --kit-root when omitted")
    parser.add_argument("--computed-on", default="local GPU")
    parser.add_argument("--generated-at", help="override generated_at timestamp")
    parser.add_argument("--training-cutoff", help="override the checkpoint training cutoff")
    args = parser.parse_args(argv)

    kit_root = args.kit_root.resolve()
    run_dir = args.run_dir.resolve()
    summary_path = run_dir / "summary.csv"
    meta_path = run_dir / "infer_meta.json"
    if not summary_path.is_file():
        raise SystemExit(f"missing {summary_path}")
    if not meta_path.is_file():
        raise SystemExit(f"missing {meta_path}")

    with summary_path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    row = _select_summary_row(rows, args.code, args.scale)
    code = row["code"]
    scale = row["scale"]

    npz_candidates = sorted(run_dir.glob("*.npz"))
    if args.code and args.scale:
        npz_candidates = [
            path for path in npz_candidates if path.name.startswith(f"{code}_{scale}_")
        ]
    if len(npz_candidates) != 1:
        raise SystemExit(f"expected exactly one npz for the selected case, found {len(npz_candidates)}")
    npz_path = npz_candidates[0]

    meta = json.loads(meta_path.read_text(encoding="utf-8"))

    with np.load(npz_path, allow_pickle=True) as data:
        close = np.asarray(data["pred_close"], dtype=np.float64)
        anchor_close = float(data["prev_close"])
        future_ts = data["fut_ts"]

    if close.ndim != 2 or not np.isfinite(close).all():
        raise SystemExit(f"invalid pred_close in {npz_path}: shape={close.shape}")
    k_paths, horizon = (int(close.shape[0]), int(close.shape[1]))
    if k_paths != int(meta["k_paths"]):
        raise SystemExit(f"npz has {k_paths} paths but infer_meta says {meta['k_paths']}")
    if horizon != int(row["Lh"]) or len(future_ts) != horizon:
        raise SystemExit(
            f"horizon mismatch: npz={horizon}, summary={row['Lh']}, timestamps={len(future_ts)}"
        )
    if not math.isfinite(anchor_close) or anchor_close <= 0:
        raise SystemExit(f"invalid prev_close: {anchor_close!r}")

    decision_time = str(row["ctx_end"])[:16]
    timestamps = [_timestamp(ts) for ts in future_ts]
    if any(ts <= decision_time for ts in timestamps):
        raise SystemExit("prediction timestamps must be after the decision time")

    term = close[:, -1] / anchor_close - 1.0
    log_paths = np.log(
        np.concatenate([np.full((k_paths, 1), anchor_close), close], axis=1)
    )
    bar_log_returns = np.diff(log_paths, axis=1)
    metrics = {
        "path_count": k_paths,
        "horizon_bars": horizon,
        "mean_return": _round(term.mean()),
        "median_return": _round(np.median(term)),
        "up_path_share": _round((term > 0).mean()),
        "return_q05": _round(np.quantile(term, 0.05)),
        "return_q95": _round(np.quantile(term, 0.95)),
        "return_std": _round(term.std(ddof=1)),
        "price_q05": _round(np.quantile(close[:, -1], 0.05), 6),
        "price_q95": _round(np.quantile(close[:, -1], 0.95), 6),
        "terminal_price_mean": _round(close[:, -1].mean(), 6),
        "terminal_price_median": _round(np.median(close[:, -1]), 6),
        "within_path_volatility": _round(bar_log_returns.std(axis=1, ddof=1).mean()),
    }

    checkpoint = str(meta.get("ckpt") or "")
    checkpoint_path = kit_root / checkpoint
    bundle_info = BUNDLES.get(Path(checkpoint).name)
    if not checkpoint or bundle_info is None:
        raise SystemExit(f"unsupported/unknown checkpoint: {checkpoint!r}")
    training_cutoff = args.training_cutoff or bundle_info["training_cutoff"]
    data_root = kit_root / str(meta.get("data_root") or "data")
    in_sample = decision_time[:10] <= training_cutoff
    code_commit = args.code_commit or _repo_head(kit_root) or "unknown"
    generated_at = args.generated_at or datetime.now(SHANGHAI).strftime("%Y-%m-%d %H:%M:%S")
    case_id = f"{code}_{scale}_{decision_time[:10].replace('-', '')}"

    notice = (
        "固定历史案例 / 预计算 / 非实时 / 非阶段三最终版；"
        "仅用于课程演示，不构成投资建议。"
    )
    if in_sample:
        notice += (
            f" 注意：锚点早于该 checkpoint 的训练截止日 {training_cutoff}，"
            "属于训练区间内案例，不能用于评估样本外预测能力。"
        )
    else:
        notice += (
            f" 本案锚点晚于该 checkpoint 的训练截止日 {training_cutoff}，"
            "属于样本外历史案例；单一案例仍不足以证明泛化能力。"
        )

    paths = np.round(close, 4).tolist()
    prediction_timestamps = timestamps
    official_outputs = {}
    for label, path in (
        ("npz", npz_path),
        ("png", npz_path.with_suffix(".png")),
        ("summary_csv", summary_path),
        ("infer_meta", meta_path),
    ):
        if path.is_file():
            try:
                relative = path.relative_to(kit_root).as_posix()
            except ValueError:
                relative = path.name
            official_outputs[label] = {
                "path": relative,
                "sha256": _sha256(path),
                "bytes": path.stat().st_size,
            }

    payload = {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "symbol": code,
        "market": "ashare",
        "period": scale,
        "anchor": decision_time,
        "decision_time": decision_time,
        "timezone": "Asia/Shanghai",
        "anchor_close": _round(anchor_close, 6),
        "history_bars": int(row["Lc"]),
        "horizon_bars": horizon,
        "k_paths": k_paths,
        "seed": int(float(row["seed"])),
        "steps": int(meta["steps"]),
        "solver": str(meta.get("solver") or ""),
        "precision": str(meta.get("precision") or ""),
        "device": str(meta.get("device") or ""),
        "per_case_seed": bool(meta.get("per_case_seed")),
        "computed_on": args.computed_on,
        "generated_at": generated_at,
        "prediction_timestamps": prediction_timestamps,
        "paths": paths,
        "metrics": metrics,
        "return_definition": (
            "terminal simple return = predicted final close / anchor_close - 1; "
            "paths contain predicted closes only"
        ),
        "model": {
            "name": "KiT-L 284M",
            "repository": CODE_REPOSITORY,
            "checkpoint": checkpoint.replace("\\", "/"),
            "checkpoint_sha256": _sha256(checkpoint_path),
            "bundle": bundle_info["bundle"],
            "training_cutoff": training_cutoff,
            "markets": bundle_info["markets"],
            "license": "AGPL-3.0",
            "code_commit": code_commit,
            "in_sample": in_sample,
        },
        "data": {
            "repository": args.dataset_repository,
            "dataset_commit": args.dataset_commit,
            "market": "ashare",
            "parquet": f"ashare/{scale}/{code}.parquet",
            "parquet_sha256": _sha256(data_root / "ashare" / scale / f"{code}.parquet"),
            "trade_dates_sha256": _sha256(data_root / "trade_dates.csv"),
            "instruments_sha256": _sha256(data_root / "instruments.json"),
            "stats_sha256": _sha256(data_root / "stats.json"),
        },
        "labels": {
            "fixed_case": True,
            "precomputed": True,
            "realtime": False,
            "stage3_final": False,
        },
        "notice": notice,
        "source": "kit",
        "is_mock": False,
        "is_precomputed": True,
        "is_realtime": False,
        "provenance": {
            "metrics_basis": "official npz pred_close and prev_close; actual future stored in npz is excluded",
            "official_outputs": official_outputs,
        },
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {args.output} ({args.output.stat().st_size} bytes)")
    print(
        f"case={case_id} k={k_paths} horizon={horizon} "
        f"median={metrics['median_return']:+.2%} up={metrics['up_path_share']:.1%} "
        f"checkpoint={Path(checkpoint).name} in_sample={in_sample}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
