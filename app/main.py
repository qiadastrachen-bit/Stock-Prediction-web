"""页面与行情 API。响应结构在这里组装，行情计算留在适配器。"""

from __future__ import annotations

import logging
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.indicators import compute_indicators
from app.fusion.service import build_fusion_report
from app.intel.adapter import UpstreamError
from app.intel.service import fetch_and_store, read_intel
from app.kit import OOS_DEMO_PATH, KitDemoError, load_kit_demo
from app.market.service import MarketUnavailableError, market_service
from app.market_data import PERIODS, RANGE_BARS, UnknownSymbolError
from app.prediction import forecast_from_candles
from app.report import build_alignment, build_report

logger = logging.getLogger("app")
STATIC_DIR = Path(__file__).resolve().parent / "static"


class UTF8JSONResponse(JSONResponse):
    media_type = "application/json; charset=utf-8"

    def render(self, content) -> bytes:
        import json

        return json.dumps(content, ensure_ascii=False).encode("utf-8")


class HealthResponse(BaseModel):
    status: str
    source: str
    is_mock: bool
    service: str
    as_of: str


class ListingResponse(BaseModel):
    symbol: str
    name: str
    market: str
    kind: str


class SearchResponse(BaseModel):
    source: str
    is_mock: bool
    query: str
    results: list[ListingResponse]


class QuoteResponse(BaseModel):
    source: str
    is_mock: bool
    symbol: str
    name: str
    market: str
    kind: str
    currency: str
    price: float
    change: float
    change_percent: float
    open: float
    prev_close: float
    high: float
    low: float
    volume: int
    updated_at: str
    session_date: str
    cached: bool = False
    stale: bool = False
    fetched_at: str | None = None


class CandleResponse(BaseModel):
    time: str
    open: float
    high: float
    low: float
    close: float
    volume: int


class HistoryResponse(BaseModel):
    source: str
    is_mock: bool
    symbol: str
    name: str
    market: str
    kind: str
    currency: str
    range: str = Field(description="1M、3M 或 6M")
    points: list[CandleResponse]
    period: str = "1d"
    as_of: str = ""
    cached: bool = False
    stale: bool = False
    fetched_at: str | None = None


class IndicatorRow(BaseModel):
    time: str
    ma5: float | None = None
    ma10: float | None = None
    ma20: float | None = None
    ma60: float | None = None
    volume_ma5: float | None = None
    volume_ma20: float | None = None
    macd_dif: float | None = None
    macd_dea: float | None = None
    macd_hist: float | None = None
    rsi14: float | None = None
    boll_mid: float | None = None
    boll_upper: float | None = None
    boll_lower: float | None = None


class IndicatorsResponse(BaseModel):
    source: str
    is_mock: bool
    symbol: str
    name: str
    market: str
    kind: str
    currency: str
    period: str
    range: str
    as_of: str
    series: list[IndicatorRow]
    cached: bool = False
    stale: bool = False
    fetched_at: str | None = None


class PredictionResponse(BaseModel):
    source: str
    is_mock: bool
    symbol: str
    name: str
    as_of: str
    horizon: str
    direction: str
    predicted_close: float
    low: float
    high: float
    last_close: float
    change: float
    change_percent: float
    confidence: str
    method: str
    reasons: list[str]
    target_date: str
    summary: str


class IntelFetchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=40)
    source: str = "all"
    limit: int = Field(default=15, ge=10, le=30)
    snapshot: bool = False


app = FastAPI(
    title="纸带 · A 股行情研判终端",
    version="1.4.0",
    default_response_class=UTF8JSONResponse,
    description=(
        "课程演示用 A 股行情、技术指标与场内外融合研判终端；"
        "真实行情失败时回退为明确标识的模拟数据。"
    ),
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def _not_found(symbol: str) -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={
            "message": f"未找到标的 {symbol}。请使用带市场前缀的 A 股代码，例如 SH600519 或 SZ000001。",
            "symbol": symbol,
            "supported": [asdict(item) for item in market_service.featured()],
        },
    )


def _market_unavailable(symbol: str, message: str | None = None) -> HTTPException:
    return HTTPException(
        status_code=503,
        detail={
            "message": message or f"真实行情暂时不可用，且未找到 {symbol} 的模拟回退数据，请稍后重试。",
            "symbol": symbol,
        },
    )


@app.middleware("http")
async def mark_mock_responses(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/v1/kit"):
        response.headers["X-Data-Source"] = "kit-precomputed"
        response.headers["Cache-Control"] = "no-store"
    elif request.url.path.startswith("/api/intel"):
        response.headers["X-Data-Source"] = "ashare-intel"
        response.headers["Cache-Control"] = "no-store"
    elif request.url.path.startswith("/api/v1"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException):
    return UTF8JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(Exception)
async def unhandled(_: Request, exc: Exception):
    logger.exception("unhandled error: %s", exc.__class__.__name__)
    return UTF8JSONResponse(
        status_code=500,
        content={
            "detail": {
                "message": "行情服务暂时不可用，请稍后重试。",
                "source": "mock",
                "is_mock": True,
            }
        },
    )


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html", media_type="text/html; charset=utf-8")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(STATIC_DIR / "favicon.svg", media_type="image/svg+xml")


@app.get("/api/v1/health", response_model=HealthResponse, summary="服务健康检查")
def health(response: Response):
    result = market_service.health()
    response.headers["X-Data-Source"] = result.meta.source
    return HealthResponse(
        status="ok",
        source=result.meta.source,
        is_mock=result.meta.is_mock,
        service="stock-quote-demo",
        as_of=result.data.session_date,
    )


@app.get("/api/v1/kit/demo", summary="读取 KiT 固定案例的预计算结果")
def kit_demo(case: str = Query("baseline", description="baseline 或 oos")):
    if case not in ("baseline", "oos"):
        raise HTTPException(
            status_code=422,
            detail={"message": "case 仅支持 baseline 或 oos", "case": case},
        )
    try:
        return load_kit_demo(OOS_DEMO_PATH if case == "oos" else None)
    except KitDemoError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "message": str(exc),
                "source": "kit",
                "is_precomputed": True,
            },
        ) from exc


@app.get("/api/v1/stocks/search", response_model=SearchResponse, summary="搜索内置演示标的")
def search(response: Response, q: str = Query("", max_length=40, description="代码或名称")):
    result = market_service.search(q)
    response.headers["X-Data-Source"] = result.meta.source
    return SearchResponse(
        source=result.meta.source,
        is_mock=result.meta.is_mock,
        query=q,
        results=[ListingResponse(**asdict(item)) for item in result.data],
    )


@app.get("/api/v1/stocks/{symbol}/quote", response_model=QuoteResponse, summary="查询报价")
def quote(symbol: str, response: Response):
    try:
        result = market_service.quote(symbol)
    except UnknownSymbolError as exc:
        raise _not_found(exc.symbol) from exc
    except MarketUnavailableError as exc:
        raise _market_unavailable(symbol, str(exc)) from exc
    response.headers["X-Data-Source"] = result.meta.source
    return QuoteResponse(
        source=result.meta.source,
        is_mock=result.meta.is_mock,
        cached=result.meta.cached,
        stale=result.meta.stale,
        fetched_at=result.meta.fetched_at,
        **asdict(result.data),
    )


@app.get("/api/v1/stocks/{symbol}/history", response_model=HistoryResponse, summary="查询 K 线")
def history(
    symbol: str,
    response: Response,
    range: str = Query("1M", description="1M、3M 或 6M"),
    period: str = Query("1d", description="1d 或 30m"),
):
    if period not in PERIODS:
        raise HTTPException(
            status_code=422,
            detail={"message": "period 仅支持 1d 或 30m", "period": period},
        )
    if range not in RANGE_BARS[period]:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "range 仅支持 1M、3M 或 6M",
                "range": range,
                "period": period,
            },
        )
    try:
        result = market_service.history(symbol, range, period)
    except UnknownSymbolError as exc:
        raise _not_found(exc.symbol) from exc
    except MarketUnavailableError as exc:
        raise _market_unavailable(symbol, str(exc)) from exc
    response.headers["X-Data-Source"] = result.meta.source
    payload = asdict(result.data)
    payload["range"] = payload.pop("range_key")
    payload["as_of"] = payload["points"][-1]["time"] if payload["points"] else ""
    return HistoryResponse(
        source=result.meta.source,
        is_mock=result.meta.is_mock,
        cached=result.meta.cached,
        stale=result.meta.stale,
        fetched_at=result.meta.fetched_at,
        **payload,
    )


@app.get(
    "/api/v1/stocks/{symbol}/indicators",
    response_model=IndicatorsResponse,
    summary="查询后端技术指标",
)
def indicators(
    symbol: str,
    response: Response,
    range: str = Query("3M", description="1M、3M 或 6M"),
    period: str = Query("1d", description="1d 或 30m"),
):
    if period not in PERIODS:
        raise HTTPException(
            status_code=422,
            detail={"message": "period 仅支持 1d 或 30m", "period": period},
        )
    if range not in RANGE_BARS[period]:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "range 仅支持 1M、3M 或 6M",
                "range": range,
                "period": period,
            },
        )
    try:
        # 短范围用更长的上下文计算指标：MA60 需要 60 根，MACD(9) 还需要额外的预热。
        # 返回序列仍严格裁回请求的 range 对应长度，并按 time 与 /history 对齐。
        context_range = "6M" if period == "1d" and range in {"1M", "3M"} else range
        result = market_service.history(symbol, context_range, period)
    except UnknownSymbolError as exc:
        raise _not_found(exc.symbol) from exc
    except MarketUnavailableError as exc:
        raise _market_unavailable(symbol, str(exc)) from exc
    response.headers["X-Data-Source"] = result.meta.source
    data = result.data
    rows = compute_indicators(data.points)[-RANGE_BARS[period][range] :]
    return IndicatorsResponse(
        source=result.meta.source,
        is_mock=result.meta.is_mock,
        symbol=data.symbol,
        name=data.name,
        market=data.market,
        kind=data.kind,
        currency=data.currency,
        period=data.period,
        range=range,
        as_of=data.points[-1].time if data.points else "",
        series=rows,
        cached=result.meta.cached,
        stale=result.meta.stale,
        fetched_at=result.meta.fetched_at,
    )


@app.get("/api/v1/stocks/{symbol}/prediction", response_model=PredictionResponse, summary="查询下一交易日预测")
def prediction(symbol: str, response: Response):
    try:
        result = market_service.history(symbol, "3M", "1d")
    except UnknownSymbolError as exc:
        raise _not_found(exc.symbol) from exc
    except MarketUnavailableError as exc:
        raise _market_unavailable(symbol, str(exc)) from exc
    response.headers["X-Data-Source"] = result.meta.source
    series = result.data
    forecast = forecast_from_candles(series.points)
    return PredictionResponse(
        source=result.meta.source,
        is_mock=result.meta.is_mock,
        symbol=series.symbol,
        name=series.name,
        **asdict(forecast),
    )


@app.get("/api/v1/stocks/{symbol}/report", summary="生成时间对齐的单股自动研判报告")
def stock_report(
    symbol: str,
    response: Response,
    period: str = Query("1d", description="1d 或 30m"),
    range: str = Query("3M", description="1M、3M 或 6M"),
    window_hours: int = Query(72, ge=1, le=720, description="新闻回看窗口（小时）"),
    decision_time: str | None = Query(None, description="可选：历史决策时刻 YYYY-MM-DD HH:MM"),
):
    if period not in PERIODS:
        raise HTTPException(
            status_code=422,
            detail={"message": "period 仅支持 1d 或 30m", "period": period},
        )
    if range not in RANGE_BARS[period]:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "range 仅支持 1M、3M 或 6M",
                "range": range,
                "period": period,
            },
        )
    try:
        report = build_report(
            symbol,
            period=period,
            range_key=range,
            window_hours=window_hours,
            decision_time=decision_time,
        )
    except UnknownSymbolError as exc:
        raise _not_found(exc.symbol) from exc
    except MarketUnavailableError as exc:
        raise _market_unavailable(symbol, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"message": str(exc)}) from exc
    response.headers["X-Data-Source"] = report["sources"]["market"]
    return report


@app.get("/api/v1/stocks/{symbol}/alignment", summary="返回 decision_time 对齐时间线")
def stock_alignment(
    symbol: str,
    response: Response,
    period: str = Query("1d", description="1d 或 30m"),
    range: str = Query("3M", description="1M、3M 或 6M"),
    window_hours: int = Query(72, ge=1, le=720, description="新闻回看窗口（小时）"),
    decision_time: str | None = Query(None, description="可选：历史决策时刻 YYYY-MM-DD HH:MM"),
):
    if period not in PERIODS:
        raise HTTPException(
            status_code=422,
            detail={"message": "period 仅支持 1d 或 30m", "period": period},
        )
    if range not in RANGE_BARS[period]:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "range 仅支持 1M、3M 或 6M",
                "range": range,
                "period": period,
            },
        )
    try:
        alignment = build_alignment(
            symbol,
            period=period,
            range_key=range,
            window_hours=window_hours,
            decision_time=decision_time,
        )
    except UnknownSymbolError as exc:
        raise _not_found(exc.symbol) from exc
    except MarketUnavailableError as exc:
        raise _market_unavailable(symbol, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"message": str(exc)}) from exc
    response.headers["X-Data-Source"] = alignment["sources"]["market"]
    return alignment


@app.get("/api/v1/stocks/{symbol}/fusion", summary="生成场内外融合研判（文本量化 + 盘面 + 概率）")
def stock_fusion(
    symbol: str,
    response: Response,
    period: str = Query("1d", description="1d 或 30m"),
    range: str = Query("3M", description="1M、3M 或 6M"),
    window_hours: int = Query(72, ge=1, le=720, description="新闻回看窗口（小时）"),
    decision_time: str | None = Query(None, description="可选：历史决策时刻 YYYY-MM-DD HH:MM"),
    use_llm: bool = Query(True, description="配置 LLM_API_KEY 时是否尝试调用 LLM 生成辩论"),
):
    if period not in PERIODS:
        raise HTTPException(
            status_code=422,
            detail={"message": "period 仅支持 1d 或 30m", "period": period},
        )
    if range not in RANGE_BARS[period]:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "range 仅支持 1M、3M 或 6M",
                "range": range,
                "period": period,
            },
        )
    try:
        fusion = build_fusion_report(
            symbol,
            period=period,
            range_key=range,
            window_hours=window_hours,
            decision_time=decision_time,
            use_llm=use_llm,
        )
    except UnknownSymbolError as exc:
        raise _not_found(exc.symbol) from exc
    except MarketUnavailableError as exc:
        raise _market_unavailable(symbol, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"message": str(exc)}) from exc
    response.headers["X-Data-Source"] = fusion["sources"]["market"]
    return fusion


@app.post("/api/intel/fetch", summary="抓取并入库场外信息")
def intel_fetch(body: IntelFetchRequest):
    try:
        return fetch_and_store(body.query, source=body.source, limit=body.limit, snapshot=body.snapshot)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"message": str(exc)}) from exc
    except (UpstreamError, OSError) as exc:
        logger.warning("intel fetch failed: %s", exc)
        message = str(exc) if isinstance(exc, UpstreamError) else "无法读取本地新闻快照。"
        raise HTTPException(status_code=502, detail={"message": message}) from exc


@app.get("/api/intel", summary="读取已入库的场外信息")
def intel_list(
    query: str = Query(..., min_length=1, max_length=40),
    source: str = Query("all"),
    sort: str = Query("time"),
    scope: str = Query("all"),
    before: str | None = Query(None, description="仅返回该时刻及之前的报道"),
    since: str | None = Query(None, description="仅返回该时刻及之后的报道"),
):
    if sort not in ("time", "hot"):
        raise HTTPException(
            status_code=422,
            detail={"message": "sort 仅支持 time 或 hot", "sort": sort},
        )
    try:
        return read_intel(query, source=source, sort=sort, scope=scope, before=before, since=since)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"message": str(exc)}) from exc
