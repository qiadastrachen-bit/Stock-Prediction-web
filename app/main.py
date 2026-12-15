"""页面与行情 API。响应结构在这里组装，行情计算留在适配器。"""

from __future__ import annotations

import logging
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.intel.adapter import UpstreamError
from app.intel.service import fetch_and_store, read_intel
from app.kit import KitDemoError, load_kit_demo
from app.market_data import AS_OF, RANGES, MockMarketAdapter, UnknownSymbolError
from app.prediction import forecast_from_candles

logger = logging.getLogger("app")
STATIC_DIR = Path(__file__).resolve().parent / "static"
adapter = MockMarketAdapter()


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
    title="模拟行情终端",
    version="1.0.0",
    default_response_class=UTF8JSONResponse,
    description="课程演示用行情查询。当前数据源为固定种子的模拟行情。",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def _mock_payload(data: dict) -> dict:
    return {"source": adapter.source, "is_mock": True, **data}


def _not_found(symbol: str) -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={
            "message": f"未找到演示标的 {symbol}。请使用带市场前缀的代码，例如 SH000001 或 SZ399001。",
            "symbol": symbol,
            "supported": [asdict(item) for item in adapter.supported()],
            "source": "mock",
            "is_mock": True,
        },
    )


@app.middleware("http")
async def mark_mock_responses(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/v1/kit"):
        response.headers["X-Data-Source"] = "kit-precomputed"
        response.headers["Cache-Control"] = "no-store"
    elif request.url.path.startswith("/api/v1"):
        response.headers["X-Data-Source"] = "mock"
        response.headers["Cache-Control"] = "no-store"
    elif request.url.path.startswith("/api/intel"):
        response.headers["X-Data-Source"] = "ashare-intel"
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
def health():
    return HealthResponse(
        status="ok",
        source=adapter.source,
        is_mock=True,
        service="stock-quote-demo",
        as_of=AS_OF.isoformat(),
    )


@app.get("/api/v1/kit/demo", summary="读取 KiT 固定案例的预计算结果")
def kit_demo():
    try:
        return load_kit_demo()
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
def search(q: str = Query("", max_length=40, description="代码或名称")):
    return SearchResponse(
        source=adapter.source,
        is_mock=True,
        query=q,
        results=[ListingResponse(**asdict(item)) for item in adapter.search(q)],
    )


@app.get("/api/v1/stocks/{symbol}/quote", response_model=QuoteResponse, summary="查询报价")
def quote(symbol: str):
    try:
        data = adapter.quote(symbol)
    except UnknownSymbolError as exc:
        raise _not_found(exc.symbol) from exc
    return QuoteResponse(**_mock_payload(asdict(data)))


@app.get("/api/v1/stocks/{symbol}/history", response_model=HistoryResponse, summary="查询日 K")
def history(symbol: str, range: str = Query("1M", description="1M、3M 或 6M")):
    if range not in RANGES:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "range 仅支持 1M、3M 或 6M",
                "range": range,
                "source": "mock",
                "is_mock": True,
            },
        )
    try:
        data = adapter.history(symbol, range)
    except UnknownSymbolError as exc:
        raise _not_found(exc.symbol) from exc
    payload = asdict(data)
    payload["range"] = payload.pop("range_key")
    return HistoryResponse(**_mock_payload(payload))


@app.get("/api/v1/stocks/{symbol}/prediction", response_model=PredictionResponse, summary="查询下一交易日预测")
def prediction(symbol: str):
    try:
        series = adapter.history(symbol, "3M")
    except UnknownSymbolError as exc:
        raise _not_found(exc.symbol) from exc
    forecast = forecast_from_candles(series.points)
    return PredictionResponse(
        **_mock_payload({"symbol": series.symbol, "name": series.name, **asdict(forecast)})
    )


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
):
    if sort not in ("time", "hot"):
        raise HTTPException(
            status_code=422,
            detail={"message": "sort 仅支持 time 或 hot", "sort": sort},
        )
    try:
        return read_intel(query, source=source, sort=sort, scope=scope)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"message": str(exc)}) from exc
