"use strict";

const COLOR = { up: "#ff5c61", down: "#2fbf71", flat: "#9aa3b5" };
const DEFAULT_SYMBOL = "SH000001";

const DIRECTION_LABEL = { up: "看多", down: "看空", flat: "中性" };
const CONFIDENCE_LABEL = { low: "低", medium: "中", high: "高" };

const state = {
  symbol: DEFAULT_SYMBOL,
  range: "3M",
  period: "1d",
  indicator: "macd",
  view: "candle",
  quote: null,
  history: null,
  indicators: null,
  prediction: null,
  composing: false,
  intelQuery: "",
  intelSource: "all",
  intelSort: "hot",
  intelScope: "all",
  intelShowRaw: false,
  intel: null,
  lastFetch: null,
  kit: null,
  kitCase: "baseline",
  report: null,
  fusion: null,
  reportDecisionTime: "",
  alignment: null,
};

let symbolToken = 0;
let intelToken = 0;
let historyToken = 0;
let predictionToken = 0;
let chartPlot = null;
let activeIndex = null;
let lastDrawKey = "";
let dataVersion = 0;
let reportToken = 0;
let fusionToken = 0;
let alignmentToken = 0;
let alignmentChartMeta = null;
let suggestTimer = 0;
let suggestController = null;
let suggestIndex = -1;
const busy = { symbol: false, history: false };

const input = document.querySelector("#symbol-input");
const form = document.querySelector("#search-form");
const searchButton = document.querySelector("#search-button");
const suggestions = document.querySelector("#suggestions");
const shortcuts = document.querySelector("#shortcuts");
const banner = document.querySelector("#banner");
const bannerText = document.querySelector("#banner-text");
const bannerActions = document.querySelector("#banner-actions");
const statusNode = document.querySelector("#status");
const healthNode = document.querySelector("#health");
const quoteSection = document.querySelector("#quote");
const quoteName = document.querySelector("#quote-name");
const quoteSymbol = document.querySelector("#quote-symbol");
const quoteKind = document.querySelector("#quote-kind");
const quoteSession = document.querySelector("#quote-session");
const quotePrice = document.querySelector("#quote-price");
const quoteChange = document.querySelector("#quote-change");
const statOpen = document.querySelector("#stat-open");
const statPrev = document.querySelector("#stat-prev");
const statHigh = document.querySelector("#stat-high");
const statLow = document.querySelector("#stat-low");
const statVolume = document.querySelector("#stat-volume");
const statTime = document.querySelector("#stat-time");
const readout = document.querySelector("#readout");
const canvas = document.querySelector("#chart");
const indicatorCanvas = document.querySelector("#indicator-chart");
const indicatorWrap = document.querySelector("#indicator-wrap");
const chartSource = document.querySelector("#chart-source");
const legendIndicator = document.querySelector("#legend-indicator");
const legendForecast = document.querySelector("#legend-forecast");
const periodButtons = [...document.querySelectorAll("[data-period]")];
const rangeButtons = [...document.querySelectorAll("[data-range]")];
const viewButtons = [...document.querySelectorAll("[data-view]")];
const indicatorButtons = [...document.querySelectorAll("[data-indicator]")];
const predictionSection = document.querySelector("#prediction");
const predictionDirection = document.querySelector("#prediction-direction");
const predictionChange = document.querySelector("#prediction-change");
const predictionClose = document.querySelector("#prediction-close");
const predictionBand = document.querySelector("#prediction-band");
const predictionAsof = document.querySelector("#prediction-asof");
const predictionTarget = document.querySelector("#prediction-target");
const predictionSummary = document.querySelector("#prediction-summary");
const predictionConfidenceLine = document.querySelector("#prediction-confidence-line");
const predictionJump = document.querySelector("#prediction-jump");
const board = document.querySelector("#board");
const predictionReasons = document.querySelector("#prediction-reasons");
const predictionMethodText = document.querySelector("#prediction-method-text");
const predictionActions = document.querySelector("#prediction-actions");
const intelForm = document.querySelector("#intel-form");
const intelInput = document.querySelector("#intel-query");
const intelSnapshot = document.querySelector("#intel-snapshot");
const intelFetchButton = document.querySelector("#intel-fetch");
const intelMeta = document.querySelector("#intel-meta");
const sentimentSummary = document.querySelector("#sentiment-summary");
const sentimentIndexScore = document.querySelector("#sentiment-index-score");
const sentimentIndexLabel = document.querySelector("#sentiment-index-label");
const sentimentIndexDetail = document.querySelector("#sentiment-index-detail");
const reportButton = document.querySelector("#report-button");
const reportStatus = document.querySelector("#report-status");
const reportSummary = document.querySelector("#report-summary");
const reportBody = document.querySelector("#report-body");
const reportDownload = document.querySelector("#report-download");
const fusionButton = document.querySelector("#fusion-button");
const fusionStatus = document.querySelector("#fusion-status");
const fusionSummary = document.querySelector("#fusion-summary");
const fusionCards = document.querySelector("#fusion-cards");
const fusionContrib = document.querySelector("#fusion-contrib");
const fusionContribBars = document.querySelector("#fusion-contrib-bars");
const fusionContribNote = document.querySelector("#fusion-contrib-note");
const fusionDebate = document.querySelector("#fusion-debate");
const fusionGraphPanel = document.querySelector("#fusion-graph-panel");
const fusionGraph = document.querySelector("#fusion-graph");
const fusionGraphNote = document.querySelector("#fusion-graph-note");
const fusionMl = document.querySelector("#fusion-ml");
const fusionBody = document.querySelector("#fusion-body");
const fusionDownload = document.querySelector("#fusion-download");
const alignmentSection = document.querySelector("#alignment");
const alignmentRefresh = document.querySelector("#alignment-refresh");
const alignmentStatus = document.querySelector("#alignment-status");
const alignmentMeta = document.querySelector("#alignment-meta");
const alignmentBody = document.querySelector("#alignment-body");
const alignmentCards = document.querySelector("#alignment-cards");
const alignmentSeries = document.querySelector("#alignment-series");
const alignmentRows = document.querySelector("#alignment-rows");
const alignmentChartCanvas = document.querySelector("#alignment-chart");
const alignmentChartTip = document.querySelector("#alignment-chart-tip");
const intelList = document.querySelector("#intel-list");
const intelRawToggle = document.querySelector("#intel-raw-toggle");
const intelSourceButtons = [...document.querySelectorAll("[data-intel-source]")];
const intelScope = document.querySelector("#intel-scope");
const intelSortButtons = [...document.querySelectorAll("[data-intel-sort]")];
const kitSection = document.querySelector("#kit");
const kitMeta = document.querySelector("#kit-meta");
const kitWarning = document.querySelector("#kit-warning");
const kitCaseSelect = document.querySelector("#kit-case");
const kitCaseBadge = document.querySelector("#kit-case-badge");
const kitAlignedLink = document.querySelector("#kit-aligned-link");
const kitMetrics = document.querySelector("#kit-metrics");
const kitStatus = document.querySelector("#kit-status");
const kitMethod = document.querySelector("#kit-method");
const kitCanvas = document.querySelector("#kit-chart");

function refreshBusy() {
  const waiting = busy.symbol || busy.history;
  document.body.classList.toggle("is-loading", waiting);
  searchButton.disabled = waiting;
  rangeButtons.forEach((button) => {
    button.disabled = waiting;
  });
  viewButtons.forEach((button) => {
    button.disabled = waiting;
  });
  periodButtons.forEach((button) => {
    button.disabled = waiting;
  });
  indicatorButtons.forEach((button) => {
    button.disabled = waiting;
  });
}

function fmt(value) {
  return Number(value).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function fmtVol(value) {
  const number = Number(value);
  if (number >= 1e8) return `${(number / 1e8).toFixed(2)}亿`;
  if (number >= 1e4) return `${(number / 1e4).toFixed(2)}万`;
  return number.toLocaleString("zh-CN");
}

function fmtSigned(value) {
  const number = Number(value);
  const text = fmt(number);
  return number > 0 ? `+${text}` : text;
}

function fmtPct(value, digits = 1, signed = false) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "—";
  const text = `${(number * 100).toFixed(digits)}%`;
  return signed && number > 0 ? `+${text}` : text;
}

function direction(value) {
  const number = Number(value);
  if (number > 0) return "up";
  if (number < 0) return "down";
  return "flat";
}

function fmtClock(iso) {
  const matched = String(iso).match(/^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/);
  return matched ? `${matched[1]} ${matched[2]}` : String(iso);
}

const SOURCE_LABELS = { sina: "新浪" };

function sourceLabel(payload) {
  if (!payload || payload.is_mock !== false) return "模拟行情 / DEMO";
  const name = SOURCE_LABELS[payload.source] || payload.source || "真实行情";
  const cache = payload.cached ? (payload.stale ? " · 过期缓存" : " · 缓存") : "";
  return `真实行情 · ${name}${cache}`;
}

function near(left, right) {
  return Math.abs(Number(left) - Number(right)) < 0.011;
}

function messageFrom(detail, fallback) {
  if (detail && typeof detail === "object" && !Array.isArray(detail) && detail.message) {
    return detail.message;
  }
  if (typeof detail === "string" && detail.trim()) return detail;
  return fallback;
}

function intelQueryFrom(symbol) {
  const text = String(symbol || "");
  const matched = text.trim().match(/^(?:SH|SZ|BJ)?([0-9]{6})(?:\.(?:SH|SZ|BJ))?$/i);
  return matched ? matched[1] : text.trim();
}

async function api(path, options = {}) {
  const method = options.method || "GET";
  const headers = { Accept: "application/json" };
  if (options.body) headers["Content-Type"] = "application/json";
  let response;
  try {
    response = await fetch(path, {
      method,
      headers,
      body: options.body ? JSON.stringify(options.body) : undefined,
    });
  } catch (cause) {
    const error = new Error("无法连接行情服务。请确认页面和接口来自同一个服务，然后重试。");
    error.kind = "network";
    error.cause = cause;
    throw error;
  }
  let body = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (!response.ok) {
    const detail = body && body.detail;
    const error = new Error(messageFrom(detail, "行情服务暂时不可用，请重试。"));
    error.kind = response.status === 404 ? "not_found" : "server";
    error.status = response.status;
    error.detail = detail;
    throw error;
  }
  return body;
}

function applySource(payload) {
  const mock = !payload || payload.is_mock !== false;
  document.querySelectorAll("[data-source-badge]").forEach((node) => {
    node.textContent = sourceLabel(payload);
    node.classList.toggle("is-live", !mock);
  });
}

function clearBanner() {
  banner.hidden = true;
  banner.classList.remove("is-warn");
  bannerText.textContent = "";
  bannerActions.replaceChildren();
}

function showBanner(message, { retry = false, symbols = [], warn = false } = {}) {
  banner.hidden = false;
  banner.classList.toggle("is-warn", warn);
  bannerText.textContent = message;
  bannerActions.replaceChildren();
  if (retry) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "重试";
    button.addEventListener("click", () => loadSymbol(state.symbol || input.value || DEFAULT_SYMBOL));
    bannerActions.append(button);
  }
  symbols.forEach((item) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = `${item.symbol} ${item.name}`;
    button.addEventListener("click", () => {
      hideSuggestions();
      loadSymbol(item.symbol);
    });
    bannerActions.append(button);
  });
}

function setBusy() {
  refreshBusy();
}

function setText(node, value) {
  node.textContent = value;
}

function renderPending(symbol) {
  quoteSection.dataset.state = "loading";
  setText(quoteName, symbol);
  setText(quoteSymbol, "");
  setText(quoteKind, "");
  setText(quoteSession, "正在读取行情");
  setText(quotePrice, "…");
  quotePrice.className = "price flat";
  setText(quoteChange, "…");
  quoteChange.className = "change flat";
  [statOpen, statPrev, statHigh, statLow, statVolume, statTime].forEach((node) => setText(node, "…"));
}

function renderEmpty(symbol) {
  quoteSection.dataset.state = "error";
  setText(quoteName, symbol || "无行情");
  setText(quoteSymbol, "");
  setText(quoteKind, "");
  setText(quoteSession, "没有可展示的报价");
  setText(quotePrice, "—");
  quotePrice.className = "price flat";
  setText(quoteChange, "—");
  quoteChange.className = "change flat";
  [statOpen, statPrev, statHigh, statLow, statVolume, statTime].forEach((node) => setText(node, "—"));
  setText(readout, "暂无走势");
  document.title = "纸带 · A 股行情终端";
}

function renderQuote(quote) {
  const dir = direction(quote.change);
  quoteSection.dataset.state = "ready";
  setText(quoteName, quote.name);
  setText(quoteSymbol, quote.symbol);
  setText(quoteKind, quote.kind === "index" ? "指数" : "股票");
  setText(quoteSession, `${quote.is_mock === false ? "行情时间" : "模拟收盘日"} ${fmtClock(quote.updated_at)}`);
  setText(quotePrice, fmt(quote.price));
  quotePrice.className = `price ${dir}`;
  setText(quoteChange, `${fmtSigned(quote.change)}    ${fmtSigned(quote.change_percent)}%`);
  quoteChange.className = `change ${dir}`;
  setText(statOpen, fmt(quote.open));
  setText(statPrev, fmt(quote.prev_close));
  setText(statHigh, fmt(quote.high));
  setText(statLow, fmt(quote.low));
  setText(statVolume, fmtVol(quote.volume));
  setText(statTime, fmtClock(quote.updated_at));
  applySource(quote);
  document.title = `${quote.name} ${fmt(quote.price)} · 纸带`;
  markActiveChip(quote.symbol);
}

function candleTone(point, prev) {
  const basis = prev ? prev.close : point.open;
  if (point.close - basis > 0.0001) return "up";
  if (basis - point.close > 0.0001) return "down";
  return "flat";
}

function consistent(quote, history) {
  const points = history.points || [];
  const last = points[points.length - 1];
  const prev = points[points.length - 2];
  if (!quote || !last || !prev) return false;
  if (history.period === "30m") {
    return near(last.close, quote.price)
      && last.time.slice(0, 10) === quote.session_date;
  }
  return near(last.close, quote.price)
    && near(last.open, quote.open)
    && near(last.high, quote.high)
    && near(last.low, quote.low)
    && Number(last.volume) === Number(quote.volume)
    && near(prev.close, quote.prev_close)
    && last.time === quote.session_date;
}

function renderReadout(point, prev) {
  readout.replaceChildren();
  if (!point) {
    readout.textContent = "暂无走势";
    return;
  }
  const tone = candleTone(point, prev);
  const close = document.createElement("span");
  close.className = tone;
  close.textContent = fmt(point.close);
  readout.append(
    `${point.time}  开 ${fmt(point.open)}  高 ${fmt(point.high)}  低 ${fmt(point.low)}  收 `,
    close,
    `  量 ${fmtVol(point.volume)}`,
  );
}

function numeric(value) {
  return value == null ? null : Number(value);
}

function indicatorRows(points = (state.history && state.history.points) || []) {
  const series = state.indicators && Array.isArray(state.indicators.series) ? state.indicators.series : [];
  const byTime = new Map(series.map((row) => [row.time, row]));
  return points.map((point) => byTime.get(point.time) || {});
}

function indicatorValues(rows, key) {
  return rows.map((row) => numeric(row[key]));
}

function periodLabel() {
  return state.period === "1d" ? "日线" : "30 分钟";
}

function renderChartSource() {
  if (!chartSource) return;
  if (!state.history) {
    chartSource.textContent = "";
    return;
  }
  const time = state.history.as_of || "";
  const fetched = state.history.fetched_at ? ` · 拉取 ${fmtClock(state.history.fetched_at)}` : "";
  chartSource.textContent = `${sourceLabel(state.history)} · ${periodLabel()} · 最新 K 线 ${time}${fetched}`;
}

function drawChart() {
  const wrap = canvas.parentElement;
  const width = wrap.clientWidth;
  const height = wrap.clientHeight;
  const points = state.history && state.history.points ? state.history.points : [];
  const forecast = state.period === "1d" && state.prediction && state.prediction.symbol === state.symbol
    ? state.prediction
    : null;
  const drawKey = [
    width, height, state.symbol, state.range, state.view, activeIndex, points.length,
    state.period, state.indicator, dataVersion,
    forecast ? forecast.predicted_close : "",
    forecast ? forecast.low : "",
    forecast ? forecast.high : "",
  ].join(":");
  if (drawKey === lastDrawKey) return;
  lastDrawKey = drawKey;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = Math.max(1, Math.floor(width * dpr));
  canvas.height = Math.max(1, Math.floor(height * dpr));
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = "#0e1218";
  ctx.fillRect(0, 0, width, height);
  chartPlot = null;

  if (!points.length || width < 40 || height < 40) {
    ctx.fillStyle = COLOR.flat;
    ctx.font = "14px Segoe UI, Microsoft YaHei, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(width < 40 ? "" : "暂无走势", width / 2, height / 2);
    renderReadout(null, null);
    return;
  }

  const pad = { l: 10, r: 74, t: 16, b: 28 };
  const gap = 16;
  const volH = Math.max(52, Math.round(height * 0.22));
  const priceH = height - pad.t - pad.b - gap - volH;
  const volTop = pad.t + priceH + gap;
  const rows = indicatorRows(points);
  const ma5 = indicatorValues(rows, "ma5");
  const ma20 = indicatorValues(rows, "ma20");
  const bollUpper = state.indicator === "boll" ? indicatorValues(rows, "boll_upper") : [];
  const bollMid = state.indicator === "boll" ? indicatorValues(rows, "boll_mid") : [];
  const bollLower = state.indicator === "boll" ? indicatorValues(rows, "boll_lower") : [];
  let min = Infinity;
  let max = -Infinity;
  let maxVol = 1;
  points.forEach((point, index) => {
    min = Math.min(min, point.low);
    max = Math.max(max, point.high);
    if (ma5[index] != null) {
      min = Math.min(min, ma5[index]);
      max = Math.max(max, ma5[index]);
    }
    if (ma20[index] != null) {
      min = Math.min(min, ma20[index]);
      max = Math.max(max, ma20[index]);
    }
    maxVol = Math.max(maxVol, point.volume);
  });
  [...bollUpper, ...bollMid, ...bollLower].forEach((value) => {
    if (value == null) return;
    min = Math.min(min, value);
    max = Math.max(max, value);
  });
  if (forecast) {
    min = Math.min(min, forecast.low);
    max = Math.max(max, forecast.high);
  }
  const span = max - min || 1;
  min -= span * 0.08;
  max += span * 0.08;
  const plotW = width - pad.l - pad.r;
  const slot = plotW / points.length;
  const candleW = Math.max(1.5, Math.min(12, slot * 0.62));
  const yPrice = (value) => pad.t + ((max - value) / (max - min)) * priceH;
  const yVol = (value) => volTop + volH - (value / maxVol) * (volH - 4);

  if (!state.history || state.history.is_mock !== false) {
    ctx.save();
    ctx.globalAlpha = 0.14;
    ctx.fillStyle = COLOR.up;
    ctx.font = "700 42px Segoe UI, Microsoft YaHei, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("DEMO", pad.l + plotW / 2, pad.t + priceH / 2);
    ctx.restore();
  }

  ctx.strokeStyle = "rgba(255,255,255,0.06)";
  ctx.fillStyle = COLOR.flat;
  ctx.font = "11px Consolas, Microsoft YaHei, sans-serif";
  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  for (let i = 0; i < 4; i += 1) {
    const value = max - ((max - min) * i) / 3;
    const y = yPrice(value);
    ctx.beginPath();
    ctx.moveTo(pad.l, y);
    ctx.lineTo(width - pad.r, y);
    ctx.stroke();
    ctx.fillText(fmt(value), width - pad.r + 8, y);
  }

  ctx.beginPath();
  ctx.moveTo(pad.l, volTop - gap / 2);
  ctx.lineTo(width - pad.r, volTop - gap / 2);
  ctx.stroke();
  ctx.textAlign = "left";
  ctx.textBaseline = "top";
  ctx.fillText(fmtVol(maxVol), pad.l, volTop + 2);

  if (forecast) {
    const yHigh = yPrice(forecast.high);
    const yLow = yPrice(forecast.low);
    const yPred = yPrice(forecast.predicted_close);
    ctx.fillStyle = "rgba(226,177,90,0.12)";
    ctx.fillRect(pad.l, Math.min(yHigh, yLow), plotW, Math.max(1, Math.abs(yLow - yHigh)));
    ctx.save();
    ctx.strokeStyle = "#e2b15a";
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(pad.l, yPred);
    ctx.lineTo(width - pad.r, yPred);
    ctx.stroke();
    ctx.restore();
    ctx.fillStyle = "#e2b15a";
    ctx.textAlign = "left";
    ctx.textBaseline = "bottom";
    ctx.fillText("预测", pad.l + 4, yPred - 2);
  }

  points.forEach((point, index) => {
    const prev = index > 0 ? points[index - 1] : null;
    const tone = candleTone(point, prev);
    const x = pad.l + slot * index + slot / 2;
    const color = COLOR[tone];
    ctx.fillStyle = color;
    ctx.globalAlpha = 0.8;
    ctx.fillRect(x - candleW / 2, yVol(point.volume), candleW, volTop + volH - yVol(point.volume));
    ctx.globalAlpha = 1;
    if (state.view === "line") return;
    ctx.strokeStyle = color;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x, yPrice(point.high));
    ctx.lineTo(x, yPrice(point.low));
    ctx.stroke();
    const top = yPrice(Math.max(point.open, point.close));
    const bottom = yPrice(Math.min(point.open, point.close));
    ctx.fillRect(x - candleW / 2, top, candleW, Math.max(1, bottom - top));
  });

  if (state.view === "line") {
    ctx.beginPath();
    ctx.strokeStyle = "#d7deea";
    ctx.lineWidth = 1.6;
    points.forEach((point, index) => {
      const x = pad.l + slot * index + slot / 2;
      const y = yPrice(point.close);
      if (index === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
  }

  strokeSeries(ctx, ma5, "#e2b15a", yPrice, pad, slot);
  strokeSeries(ctx, ma20, "#c8cdd8", yPrice, pad, slot);
  if (state.indicator === "boll") {
    strokeSeries(ctx, bollMid, "#b794f6", yPrice, pad, slot);
    strokeSeries(ctx, bollUpper, "#7aa2ff", yPrice, pad, slot);
    strokeSeries(ctx, bollLower, "#7aa2ff", yPrice, pad, slot);
  }

  const lastIndex = points.length - 1;
  const lastX = pad.l + slot * lastIndex + slot / 2;
  ctx.fillStyle = "#e2b15a";
  ctx.beginPath();
  ctx.arc(lastX, yPrice(points[lastIndex].close), 3.5, 0, Math.PI * 2);
  ctx.fill();

  ctx.fillStyle = COLOR.flat;
  ctx.textBaseline = "alphabetic";
  const ticks = [...new Set([0, Math.floor((points.length - 1) / 2), points.length - 1])];
  ticks.forEach((index) => {
    const label = points[index].time.slice(5);
    if (index === 0) {
      ctx.textAlign = "left";
      ctx.fillText(label, pad.l, height - 8);
    } else if (index === points.length - 1) {
      ctx.textAlign = "right";
      ctx.fillText(label, width - pad.r, height - 8);
    } else {
      ctx.textAlign = "center";
      ctx.fillText(label, pad.l + slot * index + slot / 2, height - 8);
    }
  });

  const hoverIndex = activeIndex != null && points[activeIndex] ? activeIndex : null;
  if (hoverIndex != null) {
    const x = pad.l + slot * hoverIndex + slot / 2;
    ctx.save();
    ctx.strokeStyle = "rgba(226,177,90,0.55)";
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(x, pad.t);
    ctx.lineTo(x, height - pad.b);
    ctx.stroke();
    ctx.restore();
  }

  chartPlot = { pad, slot, points };
  const shown = hoverIndex == null ? points.length - 1 : hoverIndex;
  renderReadout(points[shown], shown > 0 ? points[shown - 1] : null);
  const viewLabel = state.view === "line" ? "收盘线" : "K";
  const sourceText = state.history && state.history.is_mock === false ? "真实行情" : "模拟数据";
  canvas.setAttribute(
    "aria-label",
    `${state.quote ? state.quote.name : state.symbol} ${state.period === "1d" ? "日线" : "30分钟"} ${state.range} ${viewLabel}与成交量，${sourceText}`,
  );
  renderChartSource();
}

function strokeSeries(ctx, values, color, yPrice, pad, slot) {
  ctx.beginPath();
  ctx.strokeStyle = color;
  ctx.lineWidth = 1.25;
  let started = false;
  values.forEach((value, index) => {
    if (value == null) return;
    const x = pad.l + slot * index + slot / 2;
    const y = yPrice(value);
    if (!started) {
      ctx.moveTo(x, y);
      started = true;
    } else {
      ctx.lineTo(x, y);
    }
  });
  if (started) ctx.stroke();
}

function drawIndicatorChart() {
  if (!indicatorCanvas || !indicatorWrap) return;
  const width = indicatorWrap.clientWidth;
  const height = indicatorWrap.clientHeight;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  indicatorCanvas.width = Math.max(1, Math.floor(width * dpr));
  indicatorCanvas.height = Math.max(1, Math.floor(height * dpr));
  const ctx = indicatorCanvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = "#0e1218";
  ctx.fillRect(0, 0, width, height);
  if (indicatorWrap.hidden || width < 40 || height < 40) return;
  const points = (state.history && state.history.points) || [];
  const rows = indicatorRows(points);
  const pad = { l: 10, r: 74, t: 18, b: 18 };
  const plotW = width - pad.l - pad.r;
  const plotH = height - pad.t - pad.b;
  const slot = plotW / Math.max(1, points.length);
  ctx.fillStyle = "rgba(154,163,181,0.9)";
  ctx.font = "11px Consolas, Microsoft YaHei, monospace";
  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  ctx.fillText(state.indicator === "macd" ? "MACD(12,26,9)" : "RSI14", pad.l, 9);

  if (state.indicator === "rsi") {
    const values = indicatorValues(rows, "rsi14");
    const finite = values.filter((value) => value != null && Number.isFinite(value));
    if (!finite.length) return;
    const y = (value) => pad.t + ((100 - value) / 100) * plotH;
    ctx.save();
    ctx.strokeStyle = "rgba(255,255,255,0.14)";
    ctx.setLineDash([3, 4]);
    [30, 70].forEach((level) => {
      ctx.beginPath();
      ctx.moveTo(pad.l, y(level));
      ctx.lineTo(width - pad.r, y(level));
      ctx.stroke();
    });
    ctx.restore();
    strokeSeries(ctx, values, "#e2b15a", y, pad, slot);
    return;
  }

  if (state.indicator === "macd") {
    const dif = indicatorValues(rows, "macd_dif");
    const dea = indicatorValues(rows, "macd_dea");
    const hist = indicatorValues(rows, "macd_hist");
    const finite = [...dif, ...dea, ...hist].filter((value) => value != null && Number.isFinite(value));
    if (!finite.length) return;
    let low = Math.min(0, ...finite);
    let high = Math.max(0, ...finite);
    const span = high - low || 1;
    low -= span * 0.12;
    high += span * 0.12;
    const y = (value) => pad.t + ((high - value) / (high - low)) * plotH;
    const zeroY = y(0);
    ctx.strokeStyle = "rgba(255,255,255,0.14)";
    ctx.beginPath();
    ctx.moveTo(pad.l, zeroY);
    ctx.lineTo(width - pad.r, zeroY);
    ctx.stroke();
    const barW = Math.max(1.2, Math.min(7, slot * 0.55));
    hist.forEach((value, index) => {
      if (value == null || !Number.isFinite(value)) return;
      const x = pad.l + slot * index + slot / 2;
      ctx.fillStyle = value >= 0 ? COLOR.up : COLOR.down;
      ctx.globalAlpha = 0.6;
      if (value >= 0) ctx.fillRect(x - barW / 2, y(value), barW, Math.max(1, zeroY - y(value)));
      else ctx.fillRect(x - barW / 2, zeroY, barW, Math.max(1, y(value) - zeroY));
      ctx.globalAlpha = 1;
    });
    strokeSeries(ctx, dif, "#e2b15a", y, pad, slot);
    strokeSeries(ctx, dea, "#7aa2ff", y, pad, slot);
  }
}

function syncPeriodButtons() {
  periodButtons.forEach((button) => {
    button.setAttribute("aria-pressed", button.dataset.period === state.period ? "true" : "false");
  });
  syncViewButtons();
}

function syncIndicatorButtons() {
  indicatorButtons.forEach((button) => {
    button.setAttribute("aria-pressed", button.dataset.indicator === state.indicator ? "true" : "false");
  });
  if (legendIndicator) {
    legendIndicator.textContent = state.indicator === "macd"
      ? "MACD(12,26,9)"
      : state.indicator === "rsi"
        ? "RSI14"
        : "BOLL(20,2)";
  }
  if (legendForecast) legendForecast.hidden = state.period !== "1d";
  if (indicatorWrap) indicatorWrap.hidden = state.indicator === "boll";
}

function hoverFromEvent(event) {
  if (!chartPlot) return;
  const rect = canvas.getBoundingClientRect();
  const x = event.clientX - rect.left;
  const index = Math.floor((x - chartPlot.pad.l) / chartPlot.slot);
  const next = index >= 0 && index < chartPlot.points.length ? index : null;
  if (next === activeIndex) return;
  activeIndex = next;
  drawChart();
}

function syncRangeButtons() {
  rangeButtons.forEach((button) => {
    button.setAttribute("aria-pressed", button.dataset.range === state.range ? "true" : "false");
  });
}

function syncViewButtons() {
  viewButtons.forEach((button) => {
    button.setAttribute("aria-pressed", button.dataset.view === state.view ? "true" : "false");
  });
  const title = document.querySelector("#chart-title");
  if (title) {
    const base = state.period === "1d" ? "日 K" : "30 分 K";
    title.textContent = state.view === "line" ? `${base} · 收盘线` : base;
  }
}

function readView() {
  try {
    return sessionStorage.getItem("tape-chart-view") === "line" ? "line" : "candle";
  } catch {
    return "candle";
  }
}

function rememberView(view) {
  state.view = view === "line" ? "line" : "candle";
  try {
    sessionStorage.setItem("tape-chart-view", state.view);
  } catch {
    /* 隐私模式写不进去时，本次页面仍然记住选择。 */
  }
  syncViewButtons();
  drawChart();
}

function renderJump(prediction) {
  if (!predictionJump) return;
  if (!prediction) {
    predictionJump.hidden = true;
    predictionJump.textContent = "";
    return;
  }
  const dir = DIRECTION_LABEL[prediction.direction] || "中性";
  const confidence = CONFIDENCE_LABEL[prediction.confidence] || prediction.confidence;
  predictionJump.hidden = false;
  predictionJump.textContent = `下一交易日 ${fmt(prediction.predicted_close)} · ${dir} · 置信度${confidence}`;
}

function renderPredictionPending() {
  predictionSection.dataset.state = "loading";
  predictionDirection.textContent = "…";
  predictionDirection.className = "prediction-direction flat";
  predictionChange.textContent = "…";
  predictionChange.className = "change flat";
  predictionConfidenceLine.textContent = "";
  predictionSummary.textContent = "";
  [predictionClose, predictionBand, predictionAsof, predictionTarget].forEach((node) => {
    node.textContent = "…";
  });
  predictionReasons.replaceChildren();
  predictionActions.replaceChildren();
  renderJump(null);
}

function renderPredictionEmpty(message = "没有可展示的预测") {
  predictionSection.dataset.state = "empty";
  predictionDirection.textContent = "—";
  predictionDirection.className = "prediction-direction flat";
  predictionChange.textContent = "—";
  predictionChange.className = "change flat";
  predictionConfidenceLine.textContent = message;
  predictionSummary.textContent = "";
  [predictionClose, predictionBand, predictionAsof, predictionTarget].forEach((node) => {
    node.textContent = "—";
  });
  predictionReasons.replaceChildren();
  predictionActions.replaceChildren();
  renderJump(null);
}

function renderPrediction(prediction) {
  const dir = prediction.direction === "up" || prediction.direction === "down" ? prediction.direction : "flat";
  predictionSection.dataset.state = "ready";
  predictionDirection.textContent = DIRECTION_LABEL[dir];
  predictionDirection.className = `prediction-direction ${dir}`;
  predictionChange.textContent = `${fmtSigned(prediction.change)}    ${fmtSigned(prediction.change_percent)}%`;
  predictionChange.className = `change ${dir}`;
  predictionConfidenceLine.textContent = dir === "flat"
    ? "变动小于 0.15% 的中性阈值"
    : `置信度${CONFIDENCE_LABEL[prediction.confidence] || prediction.confidence}`;
  predictionSummary.textContent = prediction.summary || "";
  predictionClose.textContent = fmt(prediction.predicted_close);
  predictionBand.textContent = `${fmt(prediction.low)} – ${fmt(prediction.high)}`;
  predictionAsof.textContent = prediction.as_of;
  predictionTarget.textContent = prediction.target_date;
  predictionReasons.replaceChildren();
  (prediction.reasons || []).forEach((reason) => {
    const item = document.createElement("li");
    item.textContent = reason;
    predictionReasons.append(item);
  });
  predictionActions.replaceChildren();
  renderJump(prediction);
  drawChart();
}

function renderPredictionError(error) {
  renderPredictionEmpty(error.message || "预测暂时不可用");
  predictionSection.dataset.state = "error";
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "重试预测";
  button.addEventListener("click", () => loadPrediction(state.symbol));
  predictionActions.replaceChildren(button);
}

function predictionMatchesQuote(prediction, quote) {
  return Boolean(prediction && quote)
    && near(prediction.last_close, quote.price)
    && prediction.as_of === quote.session_date;
}

async function loadPrediction(symbol) {
  const current = ++predictionToken;
  renderPredictionPending();
  try {
    const prediction = await api(`/api/v1/stocks/${encodeURIComponent(symbol)}/prediction`);
    if (current !== predictionToken || symbol !== state.symbol) return;
    state.prediction = prediction;
    renderPrediction(prediction);
    if (state.quote && !predictionMatchesQuote(prediction, state.quote)) {
      showBanner("预测和报价不是同一份数据，请重试。", { retry: true });
    }
  } catch (error) {
    if (current !== predictionToken || symbol !== state.symbol) return;
    state.prediction = null;
    renderPredictionError(error);
  }
}

function syncUrl() {
  const url = new URL(location.href);
  url.searchParams.set("symbol", state.symbol);
  url.searchParams.set("range", state.range);
  url.searchParams.set("period", state.period);
  url.searchParams.set("indicator", state.indicator);
  history.replaceState(null, "", url);
}

function markActiveChip(symbol) {
  document.querySelectorAll(".chip, .board-row").forEach((chip) => {
    const on = chip.dataset.symbol === symbol;
    chip.classList.toggle("is-active", on);
    if (on) chip.setAttribute("aria-current", "true");
    else chip.removeAttribute("aria-current");
  });
}

function renderChips(items) {
  shortcuts.replaceChildren();
  items.forEach((item) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "chip";
    button.dataset.symbol = item.symbol;
    button.textContent = `${item.symbol} ${item.name}`;
    button.addEventListener("click", () => {
      input.value = item.symbol;
      hideSuggestions();
      loadSymbol(item.symbol);
    });
    shortcuts.append(button);
  });
  markActiveChip(state.symbol);
}

function hideSuggestions() {
  suggestions.hidden = true;
  suggestions.replaceChildren();
  input.setAttribute("aria-expanded", "false");
  suggestIndex = -1;
}

function markSuggest() {
  const buttons = [...suggestions.querySelectorAll("button")];
  buttons.forEach((button, index) => {
    const on = index === suggestIndex;
    button.classList.toggle("is-active", on);
    button.setAttribute("aria-selected", on ? "true" : "false");
  });
  if (buttons[suggestIndex]) buttons[suggestIndex].scrollIntoView({ block: "nearest" });
}

function renderSuggestions(items) {
  suggestions.replaceChildren();
  if (!items.length) {
    hideSuggestions();
    return;
  }
  items.forEach((item) => {
    const option = document.createElement("li");
    option.setAttribute("role", "option");
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.symbol = item.symbol;
    button.textContent = `${item.symbol}  ${item.name}`;
    button.addEventListener("mousedown", (event) => {
      event.preventDefault();
      input.value = item.symbol;
      hideSuggestions();
      loadSymbol(item.symbol);
    });
    option.append(button);
    suggestions.append(option);
  });
  suggestIndex = -1;
  suggestions.hidden = false;
  input.setAttribute("aria-expanded", "true");
}

async function refreshSuggestions(query) {
  if (suggestController) suggestController.abort();
  const controller = new AbortController();
  suggestController = controller;
  try {
    const response = await fetch(`/api/v1/stocks/search?q=${encodeURIComponent(query.trim())}`, {
      headers: { Accept: "application/json" },
      signal: controller.signal,
    });
    if (!response.ok) return;
    const data = await response.json();
    if (suggestController !== controller) return;
    renderSuggestions(data.results || []);
  } catch (error) {
    if (error.name !== "AbortError") hideSuggestions();
  }
}

async function resolveInput(raw) {
  const text = raw.trim();
  if (!text) {
    showBanner("请输入股票代码或名称。", { warn: true });
    return null;
  }
  const data = await api(`/api/v1/stocks/search?q=${encodeURIComponent(text)}`);
  const upper = text.toUpperCase();
  const exact = (data.results || []).find((item) => item.symbol === upper || item.name === text);
  if (exact) return exact.symbol;
  if (data.results.length === 1) return data.results[0].symbol;
  if (data.results.length > 1) {
    renderSuggestions(data.results);
    showBanner("匹配到多个标的，请从列表中选择。", { warn: true, symbols: data.results });
    return null;
  }
  return upper;
}

async function fetchSeries(symbol, period, range) {
  const encoded = encodeURIComponent(symbol);
  const params = new URLSearchParams({ period, range });
  const [history, indicators] = await Promise.all([
    api(`/api/v1/stocks/${encoded}/history?${params}`),
    api(`/api/v1/stocks/${encoded}/indicators?${params}`),
  ]);
  return { history, indicators };
}

async function loadHistory(range) {
  const current = ++historyToken;
  const previous = state.range;
  resetAlignment();
  state.range = range;
  syncRangeButtons();
  busy.history = true;
  refreshBusy();
  statusNode.textContent = `正在读取 ${state.symbol} ${range} …`;
  try {
    const { history, indicators } = await fetchSeries(state.symbol, state.period, range);
    if (current !== historyToken) return;
    state.history = history;
    state.indicators = indicators;
    dataVersion += 1;
    activeIndex = null;
    drawChart();
    drawIndicatorChart();
    syncUrl();
    loadAlignment();
    statusNode.textContent = "";
    if (state.quote && !consistent(state.quote, history)) {
      showBanner("报价和 K 线不是同一份数据，请重试。", { retry: true });
    } else {
      clearBanner();
    }
  } catch (error) {
    if (current !== historyToken) return;
    state.range = previous;
    syncRangeButtons();
    statusNode.textContent = "";
    showBanner(error.message, { retry: true, warn: error.kind === "not_found" });
  } finally {
    if (current === historyToken) {
      busy.history = false;
      refreshBusy();
    }
  }
}

async function loadSymbol(symbol) {
  const code = String(symbol || "").trim().toUpperCase();
  if (!code) return;
  const current = ++symbolToken;
  historyToken += 1;
  predictionToken += 1;
  resetReport();
  resetFusion();
  resetAlignment();
  state.symbol = code;
  input.value = code;
  activeIndex = null;
  busy.symbol = true;
  busy.history = false;
  refreshBusy();
  clearBanner();
  statusNode.textContent = `正在读取 ${code} …`;
  renderPending(code);
  renderPredictionPending();
  markActiveChip(code);
  try {
    const encoded = encodeURIComponent(code);
    const [quote, series, predictionOutcome] = await Promise.all([
      api(`/api/v1/stocks/${encoded}/quote`),
      fetchSeries(code, state.period, state.range),
      api(`/api/v1/stocks/${encoded}/prediction`).then(
        (data) => ({ ok: true, data }),
        (error) => ({ ok: false, error }),
      ),
    ]);
    if (current !== symbolToken) return;
    state.quote = quote;
    state.history = series.history;
    state.indicators = series.indicators;
    state.symbol = quote.symbol;
    dataVersion += 1;
    input.value = quote.symbol;
    renderQuote(quote);
    drawChart();
    drawIndicatorChart();
    syncUrl();
    statusNode.textContent = "";
    if (!consistent(quote, series.history)) {
      showBanner("报价和 K 线不是同一份数据，请重试。", { retry: true });
    }
    if (predictionOutcome.ok) {
      state.prediction = predictionOutcome.data;
      renderPrediction(predictionOutcome.data);
      if (!predictionMatchesQuote(predictionOutcome.data, quote)) {
        showBanner("预测和报价不是同一份数据，请重试。", { retry: true });
      }
    } else if (predictionOutcome.error.kind === "not_found") {
      state.prediction = null;
      renderPredictionEmpty();
    } else {
      state.prediction = null;
      renderPredictionError(predictionOutcome.error);
    }
    if (quote.kind === "stock") {
      setIntelQuery(quote.symbol);
      loadIntel();
    }
    loadAlignment();
  } catch (error) {
    if (current !== symbolToken) return;
    state.quote = null;
    state.history = null;
    state.indicators = null;
    state.prediction = null;
    renderEmpty(code);
    renderPredictionEmpty();
    drawChart();
    drawIndicatorChart();
    statusNode.textContent = "";
    const symbols = error.detail && Array.isArray(error.detail.supported) ? error.detail.supported : [];
    showBanner(error.message, {
      retry: error.kind !== "not_found",
      symbols,
      warn: error.kind === "not_found",
    });
  } finally {
    if (current === symbolToken) {
      busy.symbol = false;
      refreshBusy();
    }
  }
}

async function checkHealth() {
  try {
    const health = await api("/api/v1/health");
    healthNode.textContent = health.status === "ok" ? "服务在线" : "服务异常";
    healthNode.classList.toggle("ok", health.status === "ok");
    healthNode.classList.toggle("down", health.status !== "ok");
    applySource(health);
  } catch {
    healthNode.textContent = "服务不可用";
    healthNode.classList.add("down");
  }
}

async function loadBoard() {
  try {
    const data = await api("/api/v1/stocks/search?q=");
    const listings = (data.results || []).slice(0, 4);
    const rows = await Promise.all(listings.map(async (item) => {
      const encoded = encodeURIComponent(item.symbol);
      const [quote, prediction] = await Promise.all([
        api(`/api/v1/stocks/${encoded}/quote`).catch(() => null),
        api(`/api/v1/stocks/${encoded}/prediction`).catch(() => null),
      ]);
      return { item, quote, prediction };
    }));
    board.replaceChildren();
    const head = document.createElement("div");
    head.className = "board-head";
    ["名称", "最新价", "涨跌", "预测", "预测变动"].forEach((label) => {
      const cell = document.createElement("span");
      cell.textContent = label;
      head.append(cell);
    });
    board.append(head);
    rows.forEach(({ item, quote, prediction }) => {
      const row = document.createElement("button");
      row.type = "button";
      row.className = "board-row";
      row.dataset.symbol = item.symbol;
      const name = document.createElement("span");
      name.className = "board-name";
      name.textContent = item.name;
      const price = document.createElement("span");
      price.textContent = quote ? fmt(quote.price) : "—";
      const change = document.createElement("span");
      if (quote) {
        change.className = direction(quote.change);
        change.textContent = `${fmtSigned(quote.change_percent)}%`;
      } else {
        change.textContent = "—";
      }
      const forecastDir = document.createElement("span");
      const forecastChange = document.createElement("span");
      if (prediction) {
        const tone = prediction.direction === "up" || prediction.direction === "down" ? prediction.direction : "flat";
        forecastDir.className = tone;
        forecastDir.textContent = DIRECTION_LABEL[tone] || "中性";
        forecastChange.className = tone;
        forecastChange.textContent = `${fmtSigned(prediction.change_percent)}%`;
      } else {
        forecastDir.textContent = "—";
        forecastChange.textContent = "—";
      }
      row.append(name, price, change, forecastDir, forecastChange);
      row.addEventListener("click", () => loadSymbol(item.symbol));
      board.append(row);
    });
    board.hidden = rows.length === 0;
    markActiveChip(state.symbol);
  } catch {
    board.hidden = true;
  }
}

async function loadShortcuts() {
  try {
    const data = await api("/api/v1/stocks/search?q=");
    renderChips(data.results || []);
  } catch {
    shortcuts.replaceChildren();
  }
}

function setIntelQuery(value) {
  const query = intelQueryFrom(value);
  if (query === state.intelQuery) return;
  state.intelQuery = query;
  state.lastFetch = null;
  state.intel = null;
  intelInput.value = query;
  intelList.replaceChildren();
}

function intelArticleLink(item) {
  const title = document.createElement("a");
  title.textContent = item.title;
  try {
    const link = new URL(item.url);
    if (["http:", "https:"].includes(link.protocol)) {
      title.href = link.href;
      title.target = "_blank";
      title.rel = "noopener noreferrer";
    }
  } catch {
    // 保留无有效链接的标题。
  }
  return title;
}

const SENTIMENT_LABELS = { bullish: "偏多", bearish: "偏空", neutral: "中性", no_sample: "无样本" };
const SENTIMENT_METHODS = { "rule-lexicon-event-v1": "规则基线" };

function renderSentimentSummary(index) {
  if (!sentimentSummary) return;
  if (!index || !index.sample_count) {
    sentimentSummary.hidden = true;
    return;
  }
  const label = index.label || "neutral";
  sentimentSummary.hidden = false;
  sentimentIndexScore.textContent = fmtSigned(index.score);
  sentimentIndexScore.className = `sentiment-score is-${label}`;
  sentimentIndexLabel.textContent = SENTIMENT_LABELS[label] || label;
  sentimentIndexLabel.className = `sentiment-badge is-${label}`;
  sentimentIndexDetail.textContent = `样本 ${index.sample_count} 条 · 偏多 ${index.bullish} / 偏空 ${index.bearish} / 中性 ${index.neutral} · 利好事件 ${index.positive_events} / 利空事件 ${index.negative_events} · 方法：${SENTIMENT_METHODS[index.method] || index.method || "规则基线"}`;
}

function buildIntelSentiment(item) {
  const row = document.createElement("div");
  row.className = "intel-sentiment";
  const label = item.sentiment_label || "neutral";
  const badge = document.createElement("span");
  badge.className = `sentiment-badge is-${label}`;
  badge.textContent = `${SENTIMENT_LABELS[label] || label} ${fmtSigned(item.sentiment_score ?? 0)}`;
  badge.title = `${SENTIMENT_METHODS[item.sentiment_method] || item.sentiment_method || "规则基线"}，范围 [-1, 1]`;
  row.append(badge);
  for (const event of item.sentiment_events || []) {
    const chip = document.createElement("span");
    chip.className = `event-chip is-${event.polarity}`;
    chip.textContent = event.type;
    chip.title = `${event.evidence_source === "title" ? "标题" : "正文"}证据：${event.evidence}`;
    row.append(chip);
  }
  return row;
}

function buildIntelEvidence(item) {
  const events = item.sentiment_events || [];
  if (!events.length) return null;
  const details = document.createElement("details");
  details.className = "intel-evidence";
  const summary = document.createElement("summary");
  summary.textContent = `原文证据（${events.length}）`;
  const list = document.createElement("ul");
  for (const event of events) {
    const row = document.createElement("li");
    row.textContent = `${event.type} · ${event.evidence_source === "title" ? "标题" : "正文"}：${event.evidence}`;
    list.append(row);
  }
  details.append(summary, list);
  return details;
}

function renderIntel() {
  const { intel: data, intelQuery: query, lastFetch } = state;
  const references = lastFetch?.references_added ? " · 补充出处 " + lastFetch.references_added + " 条" : "";
  const stats = lastFetch
    ? ` · ${lastFetch.mode === "snapshot" ? "本地快照" : "在线抓取"} ${lastFetch.fetched} 条 · 新增 ${lastFetch.inserted} · 跳过 ${lastFetch.skipped}${references}`
    : "";
  const warnings = lastFetch?.warnings?.length ? ` · ${lastFetch.warnings.join(" ")}` : "";
  intelList.replaceChildren();
  if (!data?.events.length) {
    renderSentimentSummary(null);
    intelMeta.textContent = query
      ? `${query} · 当前条件下没有已入库的记录${stats}${warnings}`
      : "输入股票代码或关键词开始抓取。";
    return;
  }
  const view = state.intelShowRaw ? "原始未清洗" : "已清洗";
  renderSentimentSummary(data.sentiment_index);
  intelMeta.textContent = `${query} · ${data.event_total} 个事件 / ${data.total} 条报道 · ${view}${stats}${warnings}`;
  const items = new Map(data.items.map((item) => [item.id, item]));
  for (const event of data.events) {
    const item = items.get(event.primary_id);
    const li = document.createElement("li");
    li.className = state.intelShowRaw ? "intel-item is-raw" : "intel-item";
    const head = document.createElement("div");
    head.className = "intel-item-head";
    const tag = document.createElement("span");
    tag.className = item.source === "cninfo_ann" ? "intel-tag is-ann" : "intel-tag";
    tag.textContent = item.source_label;
    const time = document.createElement("time");
    time.className = "intel-time";
    const grouped = event.report_ids.length > 1 || event.first_published_at !== item.published_at;
    time.textContent = (grouped ? "最早发布 " : "") + event.first_published_at;
    head.append(tag, intelArticleLink(item), time);
    const context = document.createElement("p");
    context.className = "intel-context";
    context.textContent = `${event.scope_label} · ${event.relation_label}`;
    const body = document.createElement("p");
    body.className = "intel-body";
    body.textContent = (state.intelShowRaw ? item.raw_content : item.clean_content) || "";
    const sentimentRow = buildIntelSentiment(item);
    const evidence = buildIntelEvidence(item);
    li.append(head, context, sentimentRow, body);
    if (evidence) li.append(evidence);

    if (event.report_ids.length > 1) {
      const details = document.createElement("details");
      details.className = "intel-reports";
      const summary = document.createElement("summary");
      summary.textContent = `查看 ${event.report_ids.length} 条报道出处`;
      const reports = document.createElement("ul");
      for (const id of event.report_ids) {
        const report = items.get(id);
        const row = document.createElement("li");
        const meta = document.createElement("span");
        meta.textContent = `${report.source_label} · ${report.published_at}`;
        row.append(intelArticleLink(report), meta);
        reports.append(row);
      }
      details.append(summary, reports);
      li.append(details);
    }
    intelList.append(li);
  }
}

async function loadIntel() {
  const query = state.intelQuery;
  if (!query) {
    renderIntel();
    return;
  }
  const token = ++intelToken;
  intelMeta.textContent = `正在读取 ${query} 的场外信息…`;
  try {
    const params = new URLSearchParams({
      query, source: state.intelSource, sort: state.intelSort, scope: state.intelScope,
    });
    const data = await api(`/api/intel?${params}`);
    if (token !== intelToken || query !== state.intelQuery) return;
    state.intel = data;
    renderIntel();
  } catch (error) {
    if (token !== intelToken || query !== state.intelQuery) return;
    intelMeta.textContent = error.message || "读取场外信息失败。";
  }
}

function resetReport() {
  reportToken += 1;
  state.report = null;
  state.reportDecisionTime = "";
  reportStatus.className = "report-status";
  reportStatus.textContent = "点击生成当前标的的综合研判。";
  reportButton.disabled = false;
  reportSummary.replaceChildren();
  reportSummary.hidden = true;
  reportBody.textContent = "";
  reportBody.hidden = true;
  reportDownload.hidden = true;
}

function reportChip(text, tone = "") {
  const chip = document.createElement("span");
  chip.className = tone ? `report-chip is-${tone}` : "report-chip";
  chip.textContent = text;
  return chip;
}

function renderReport(data) {
  reportStatus.className = "report-status";
  const newsNote = data.news.sample_count ? "" : "（窗口内无新闻，可先在下方场外信息抓取后再生成）";
  reportStatus.textContent = `已生成 · 决策时刻 ${data.decision_time} · 新闻窗口 ${data.news.window_hours} 小时 · 样本 ${data.news.sample_count} 条${newsNote}`;
  const chips = [
    reportChip(`行情来源 ${data.sources.market}${data.sources.market_is_mock ? " / 模拟" : ""}`, data.sources.market_is_mock ? "warn" : ""),
    reportChip(`技术面 ${data.technical.bias}`),
    reportChip(`联合情景 ${data.fusion.label}`),
    reportChip(data.kit.used_in_conclusion ? "KiT 已对齐" : "KiT 未对齐", data.kit.used_in_conclusion ? "" : "warn"),
  ];
  if (data.mode === "historical") chips.unshift(reportChip("历史回看"));
  reportSummary.replaceChildren(...chips);
  reportSummary.hidden = false;
  reportBody.textContent = data.markdown || "";
  reportBody.hidden = false;
  reportDownload.hidden = false;
}

async function loadReport() {
  if (!state.symbol) return;
  const token = ++reportToken;
  reportButton.disabled = true;
  reportStatus.className = "report-status";
  reportStatus.textContent = `正在生成 ${state.symbol} 的自动研判报告…`;
  try {
    const params = new URLSearchParams({ period: state.period, range: state.range });
    if (state.reportDecisionTime) params.set("decision_time", state.reportDecisionTime);
    const data = await api(`/api/v1/stocks/${encodeURIComponent(state.symbol)}/report?${params}`);
    if (token !== reportToken) return;
    state.report = data;
    renderReport(data);
  } catch (error) {
    if (token !== reportToken) return;
    state.report = null;
    reportSummary.hidden = true;
    reportBody.hidden = true;
    reportDownload.hidden = true;
    reportStatus.className = "report-status is-error";
    reportStatus.textContent = error.message || "报告生成失败，请稍后重试。";
  } finally {
    if (token === reportToken) reportButton.disabled = false;
  }
}

function downloadReport() {
  const data = state.report;
  if (!data) return;
  const stamp = String(data.decision_time || "").replace(/[^0-9]/g, "");
  const blob = new Blob([data.markdown || ""], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `${data.symbol}_report_${stamp}.md`;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

function resetFusion() {
  fusionToken += 1;
  state.fusion = null;
  fusionStatus.className = "fusion-status";
  fusionStatus.textContent = "点击生成当前标的的场内外综合分析。";
  fusionButton.disabled = false;
  fusionSummary.replaceChildren();
  fusionSummary.hidden = true;
  fusionCards.replaceChildren();
  fusionCards.hidden = true;
  fusionContrib.hidden = true;
  fusionContribBars.replaceChildren();
  fusionContribNote.textContent = "";
  fusionDebate.hidden = true;
  fusionDebate.replaceChildren();
  fusionGraphPanel.hidden = true;
  fusionGraph.replaceChildren();
  fusionGraphNote.textContent = "";
  fusionMl.hidden = true;
  fusionMl.replaceChildren();
  fusionBody.textContent = "";
  fusionBody.hidden = true;
  fusionDownload.hidden = true;
}

function fusionCard(title, value, detail, tone = "") {
  const card = document.createElement("div");
  card.className = "fusion-card";
  const heading = document.createElement("h3");
  heading.textContent = title;
  const strong = document.createElement("strong");
  strong.textContent = value;
  if (tone) strong.classList.add(`is-${tone}`);
  const paragraph = document.createElement("p");
  paragraph.textContent = detail;
  card.append(heading, strong, paragraph);
  return card;
}

function fusionTone(value) {
  const number = Number(value);
  if (number > 0) return "up";
  if (number < 0) return "down";
  return "flat";
}

function renderFusionContributions(fusion) {
  fusionContribBars.replaceChildren();
  const contributions = fusion.contributions || [];
  const maxAbs = Math.max(0.0001, ...contributions.map((item) => Math.abs(Number(item.contribution) || 0)));
  for (const item of contributions) {
    const contribution = Number(item.contribution) || 0;
    const row = document.createElement("div");
    row.className = "fusion-bar-row";
    const label = document.createElement("span");
    label.className = "fusion-bar-label";
    label.textContent = `${item.label}（权重 ${Math.round((Number(item.weight) || 0) * 100)}%）`;
    const track = document.createElement("div");
    track.className = "fusion-bar-track";
    const bar = document.createElement("i");
    bar.className = `fusion-bar ${contribution >= 0 ? "is-positive" : "is-negative"}`;
    bar.style.width = `${Math.min(50, (Math.abs(contribution) / maxAbs) * 50)}%`;
    if (contribution >= 0) bar.style.left = "50%";
    else bar.style.right = "50%";
    track.append(bar);
    const value = document.createElement("span");
    value.className = "fusion-bar-value";
    value.textContent = `${contribution >= 0 ? "+" : ""}${contribution.toFixed(4)}`;
    row.append(label, track, value);
    fusionContribBars.append(row);
  }
  fusionContribNote.textContent = `${fusion.formula}。${fusion.note}`;
  fusionContrib.hidden = false;
}

function fusionDebateSide(side, kind) {
  const card = document.createElement("div");
  card.className = `fusion-debate-card is-${kind}`;
  const heading = document.createElement("h3");
  heading.textContent = side.role || kind;
  const stance = document.createElement("p");
  stance.className = "fusion-stance";
  stance.textContent = side.stance || "";
  const list = document.createElement("ul");
  for (const point of side.points || []) {
    const item = document.createElement("li");
    const claim = document.createElement("strong");
    claim.textContent = point.claim || "";
    const evidence = document.createElement("span");
    evidence.textContent = point.evidence || "";
    item.append(claim, evidence);
    list.append(item);
  }
  card.append(heading, stance, list);
  return card;
}

function renderFusionDebate(debate) {
  fusionDebate.replaceChildren();
  const head = document.createElement("div");
  head.className = "fusion-debate-head";
  const title = document.createElement("h3");
  title.textContent = "多空辩论";
  const method = document.createElement("span");
  method.className = "fusion-panel-badge";
  method.textContent = `${debate.method || "规则辩论"} · LLM ${debate.llm_used ? "已使用" : "未使用"}`;
  head.append(title, method);
  const grid = document.createElement("div");
  grid.className = "fusion-debate-grid";
  grid.append(
    fusionDebateSide(debate.bull || {}, "bull"),
    fusionDebateSide(debate.bear || {}, "bear"),
  );
  const referee = document.createElement("div");
  referee.className = "fusion-debate-card is-referee";
  const refereeTitle = document.createElement("h3");
  refereeTitle.textContent = (debate.referee && debate.referee.role) || "裁判 / 风控";
  const verdict = document.createElement("p");
  verdict.className = "fusion-stance";
  verdict.textContent = `结论：${(debate.referee && debate.referee.verdict) || ""}`;
  const reason = document.createElement("p");
  reason.className = "fusion-stance";
  reason.textContent = `依据：${(debate.referee && debate.referee.reason) || ""}`;
  const watch = document.createElement("ul");
  for (const item of ((debate.referee && debate.referee.watch) || [])) {
    const li = document.createElement("li");
    li.textContent = item;
    watch.append(li);
  }
  referee.append(refereeTitle, verdict, reason, watch);
  grid.append(referee);
  fusionDebate.append(head, grid);
  if (debate.llm_note) {
    const note = document.createElement("p");
    note.className = "fusion-panel-note";
    note.textContent = debate.llm_note;
    fusionDebate.append(note);
  }
  fusionDebate.hidden = false;
}

function svgElement(tag, attributes = {}, text = "") {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes)) {
    if (value !== undefined && value !== null) node.setAttribute(key, String(value));
  }
  if (text) node.textContent = text;
  return node;
}

function truncateText(value, limit) {
  const text = String(value || "");
  return text.length > limit ? `${text.slice(0, limit - 1)}…` : text;
}

function renderFusionGraph(causal) {
  fusionGraph.replaceChildren();
  const graph = causal.graph || { nodes: [], edges: [] };
  const events = (graph.nodes || []).filter((node) => node.type === "event");
  const markets = (graph.nodes || []).filter((node) => node.type === "market");
  if (!events.length) {
    const empty = document.createElement("p");
    empty.className = "fusion-panel-note";
    empty.textContent = "回看窗口内没有可对齐的新闻事件。";
    fusionGraph.append(empty);
    fusionGraphNote.textContent = causal.note || "";
    fusionGraphPanel.hidden = false;
    return;
  }
  const rowHeight = 64;
  const top = 58;
  const width = 960;
  const height = top + Math.max(events.length, markets.length) * rowHeight + 18;
  const svg = svgElement("svg", {
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label": "新闻事件与股价异动关联图",
  });
  svg.append(
    svgElement("text", { x: 20, y: 26, class: "graph-title" }, "场外事件（窗口内）"),
    svgElement("text", { x: 650, y: 26, class: "graph-title" }, "盘面异动（对应交易日）"),
  );
  const eventY = new Map();
  events.forEach((node, index) => eventY.set(node.id, top + index * rowHeight + 24));
  const marketY = new Map();
  markets.forEach((node, index) => marketY.set(node.id, top + index * rowHeight + 24));

  for (const edge of graph.edges || []) {
    const sourceY = eventY.get(edge.source);
    const targetY = marketY.get(edge.target);
    if (sourceY === undefined || targetY === undefined) continue;
    const sourceNode = events.find((node) => node.id === edge.source);
    const targetNode = markets.find((node) => node.id === edge.target);
    const sentiment = sourceNode ? sourceNode.sentiment_label : "neutral";
    let stroke = COLOR.flat;
    if (edge.association === "同向异动") stroke = sentiment === "bullish" ? COLOR.up : COLOR.down;
    else if (edge.association === "反向异动") stroke = "#e2b15a";
    const path = svgElement("path", {
      d: `M 292 ${sourceY} C 460 ${sourceY}, 480 ${targetY}, 648 ${targetY}`,
      fill: "none",
      stroke,
      "stroke-width": Math.min(3, 1.1 + Math.abs(Number(edge.weight) || 0) / 6),
      "stroke-opacity": edge.association === "无显著异动" ? 0.45 : 0.85,
      "stroke-dasharray": edge.association === "无显著异动" ? "4 5" : "",
    });
    path.append(
      svgElement(
        "title",
        {},
        `${sourceNode ? sourceNode.label : "事件"} → ${targetNode ? targetNode.date : "交易日"}：`
          + `${edge.association || ""}，|异常收益| ${Math.abs(Number(edge.weight) || 0).toFixed(2)}%`,
      ),
    );
    svg.append(path);
  }

  for (const node of events) {
    const y = eventY.get(node.id);
    const group = svgElement("g", { class: "graph-node graph-event" });
    const tone = node.sentiment_label === "bullish" ? "up" : (node.sentiment_label === "bearish" ? "down" : "flat");
    group.append(
      svgElement("rect", {
        x: 20,
        y: y - 23,
        width: 272,
        height: 46,
        rx: 4,
        fill: tone === "up" ? "rgba(255,92,97,0.10)" : (tone === "down" ? "rgba(47,191,113,0.10)" : "rgba(154,163,181,0.08)"),
        stroke: tone === "up" ? "rgba(255,92,97,0.55)" : (tone === "down" ? "rgba(47,191,113,0.55)" : "rgba(154,163,181,0.4)"),
      }),
      svgElement("text", { x: 30, y: y - 5, class: "graph-node-title" }, truncateText(node.label, 24)),
      svgElement(
        "text",
        { x: 30, y: y + 14, class: "graph-node-sub" },
        `${(node.time || "").slice(5, 16)} · ${SENTIMENT_LABELS[node.sentiment_label] || node.sentiment_label || ""}`,
      ),
    );
    group.append(
      svgElement("title", {}, `${node.label || ""}\n事件类型：${(node.event_types || []).join("、")}\n异常收益：${node.abnormal_return_percent}%`),
    );
    svg.append(group);
  }

  for (const node of markets) {
    const y = marketY.get(node.id);
    const tone = fusionTone(node.abnormal_return_percent);
    const group = svgElement("g", { class: "graph-node graph-market" });
    group.append(
      svgElement("rect", {
        x: 648,
        y: y - 23,
        width: 292,
        height: 46,
        rx: 4,
        fill: tone === "up" ? "rgba(255,92,97,0.10)" : (tone === "down" ? "rgba(47,191,113,0.10)" : "rgba(154,163,181,0.08)"),
        stroke: tone === "up" ? "rgba(255,92,97,0.55)" : (tone === "down" ? "rgba(47,191,113,0.55)" : "rgba(154,163,181,0.4)"),
      }),
      svgElement("text", { x: 658, y: y - 5, class: "graph-node-title" }, `${node.date} 异常收益 ${fmtSigned(node.abnormal_return_percent)}%`),
      svgElement(
        "text",
        { x: 658, y: y + 14, class: "graph-node-sub" },
        `个股 ${fmtSigned(node.stock_return_percent)}% · 量比 ${node.volume_ratio_20 == null ? "—" : fmt(node.volume_ratio_20)}`,
      ),
    );
    group.append(svgElement("title", {}, `${node.date}\n个股涨跌：${node.stock_return_percent}%\n异常收益：${node.abnormal_return_percent}%`));
    svg.append(group);
  }
  fusionGraph.append(svg);
  const summary = causal.summary || {};
  fusionGraphNote.textContent =
    `${causal.note || ""} 窗口内 ${summary.event_count || 0} 个事件，`
    + `|异常收益| ≥ ${Number(causal.threshold_percent || 0).toFixed(1)}% 的有 ${summary.significant_count || 0} 个。`;
  fusionGraphPanel.hidden = false;
}

function fusionMetricCell(value) {
  return value == null ? "—" : String(value);
}

function renderFusionMl(ml) {
  fusionMl.replaceChildren();
  const heading = document.createElement("h3");
  heading.textContent = "机器学习融合对照（纯 Python 逻辑回归）";
  fusionMl.append(heading);
  if (!ml || !ml.available) {
    const note = document.createElement("p");
    note.className = "fusion-panel-note";
    note.textContent = (ml && ml.reason) || "ML 对照模型当前不可用。";
    fusionMl.append(note);
    fusionMl.hidden = false;
    return;
  }
  const training = ml.training || {};
  const summary = document.createElement("p");
  summary.className = "fusion-panel-note";
  summary.textContent =
    `训练 ${training.samples} 条（${training.start} ~ ${training.end}），预测日 ${training.prediction_date}；`
    + `文本特征覆盖率 ${fmtPct(ml.text_coverage, 1)}；滚动可用性：${ml.usable ? "是" : "否"}。`
    + `${ml.usable ? "" : " 模型未超过随机/多数类基线，不参与方向结论，仅作方法链路对照。"}`;
  fusionMl.append(summary);
  const table = document.createElement("table");
  table.className = "fusion-ml-table";
  const thead = document.createElement("thead");
  const headRow = document.createElement("tr");
  for (const label of ["对照模型", "滚动样本", "准确率", "AUC", "Brier"]) {
    const th = document.createElement("th");
    th.textContent = label;
    headRow.append(th);
  }
  thead.append(headRow);
  const tbody = document.createElement("tbody");
  const walk = ml.walk_forward || {};
  for (const [name, metrics] of [["仅盘面", walk.market_only], ["盘面 + 文本", walk.text_market]]) {
    const row = document.createElement("tr");
    for (const value of [
      name,
      fusionMetricCell(metrics && metrics.samples),
      fusionMetricCell(metrics && metrics.accuracy),
      fusionMetricCell(metrics && metrics.auc),
      fusionMetricCell(metrics && metrics.brier),
    ]) {
      const td = document.createElement("td");
      td.textContent = value;
      row.append(td);
    }
    tbody.append(row);
  }
  table.append(thead, tbody);
  fusionMl.append(table);
  const prediction = ml.prediction || {};
  const probabilities = document.createElement("p");
  probabilities.className = "fusion-panel-note";
  probabilities.textContent =
    `决策日上涨概率：仅盘面 ${fmtPct(prediction.market_only_probability_up, 1)}；`
    + `盘面 + 文本 ${fmtPct(prediction.text_market_probability_up, 1)}。${ml.note || ""}`;
  fusionMl.append(probabilities);
  fusionMl.hidden = false;
}

function renderFusion(data) {
  fusionStatus.className = "fusion-status";
  fusionStatus.textContent =
    `已生成 · 决策时刻 ${data.decision_time} · 新闻纳入 ${data.alignment.included_count} 条 · `
    + `上涨概率 ${fmtPct(data.fusion.probability_up, 1)}`;
  const chips = [
    reportChip(data.mode === "historical" ? "历史回看" : "当前快照"),
    reportChip(`行情 ${data.sources.market}${data.sources.market_is_mock ? " / 模拟" : ""}`, data.sources.market_is_mock ? "warn" : ""),
    reportChip(`融合 ${data.fusion.label}`),
    reportChip(`置信度 ${data.fusion.confidence_label}`),
    reportChip(data.kit.used_in_conclusion ? "KiT 已对齐" : "KiT 未对齐", data.kit.used_in_conclusion ? "" : "warn"),
    reportChip(data.debate.llm_used ? "LLM 辩论" : "规则辩论"),
  ];
  fusionSummary.replaceChildren(...chips);
  fusionSummary.hidden = false;

  const directionTone = data.fusion.direction.includes("偏多") ? "up" : (data.fusion.direction.includes("偏空") ? "down" : "flat");
  const text = data.text_features;
  const market = data.market_features;
  const causal = data.causal_graph;
  const ml = data.ml;
  const cards = [
    fusionCard(
      "下一交易日上涨概率",
      fmtPct(data.fusion.probability_up, 1),
      `历史基准 ${fmtPct(data.fusion.base_rate_up, 1)} · 方向 ${data.fusion.direction} · 置信度 ${data.fusion.confidence_label}`,
      directionTone,
    ),
    fusionCard(
      "融合分",
      fmtSigned(data.fusion.score),
      `文本×置信度 ${fmtSigned(data.fusion.text_effective_score)} · 盘面 ${fmtSigned(data.fusion.market_score)}`,
      fusionTone(data.fusion.score),
    ),
    fusionCard(
      "场外文本指数",
      fmtSigned(text.score),
      `样本 ${text.sample_count} 条 · 置信度 ${fmt(Math.round(text.confidence * 100) / 100)} · ${SENTIMENT_LABELS[text.label] || text.label}`,
      text.label === "bullish" ? "up" : (text.label === "bearish" ? "down" : "flat"),
    ),
    fusionCard(
      "场内盘面评分",
      fmtSigned(market.score),
      `${market.bias} · 收盘 ${fmt(market.close)} · 20 日 ${fmtPct(market.returns["20d"], 1, true)}`,
      market.score > 0 ? "up" : (market.score < 0 ? "down" : "flat"),
    ),
    fusionCard(
      "事件—异动",
      `${causal.summary.significant_count}/${causal.summary.event_count}`,
      `显著事件 / 全部事件 · 平均 |异常收益| ${fmt(causal.summary.mean_abs_abnormal_return_percent)}%`,
      causal.summary.significant_count ? "up" : "flat",
    ),
  ];
  if (ml && ml.available) {
    cards.push(
      fusionCard(
        "ML 对照（盘面+文本）",
        ml.usable ? fmtPct(ml.prediction.text_market_probability_up, 1) : "未采用",
        ml.usable
          ? `仅盘面 ${fmtPct(ml.prediction.market_only_probability_up, 1)} · 可用于方向对照`
          : `未超过随机/多数类基线；诊断概率 ${fmtPct(ml.prediction.market_only_probability_up, 1)} / ${fmtPct(ml.prediction.text_market_probability_up, 1)}`,
        ml.usable ? "flat" : "warn",
      ),
    );
  }
  if (data.kit.used_in_conclusion) {
    cards.push(
      fusionCard(
        "KiT 多路径评分",
        fmtSigned(data.fusion.kit_score),
        `权重 ${Math.round((data.fusion.weights.kit || 0) * 100)}% · K=${data.kit.case.k_paths} · ${data.kit.case.in_sample ? "样本内" : "样本外"}`,
        fusionTone(data.fusion.kit_score),
      ),
    );
  }
  fusionCards.replaceChildren(...cards);
  fusionCards.hidden = false;
  renderFusionContributions(data.fusion);
  renderFusionDebate(data.debate);
  renderFusionGraph(causal);
  renderFusionMl(ml);
  fusionBody.textContent = data.markdown || "";
  fusionBody.hidden = false;
  fusionDownload.hidden = false;
}

async function loadFusion() {
  if (!state.symbol) return;
  const token = ++fusionToken;
  fusionButton.disabled = true;
  fusionStatus.className = "fusion-status";
  fusionStatus.textContent = `正在生成 ${state.symbol} 的场内外融合研判…`;
  try {
    const params = new URLSearchParams({ period: state.period, range: state.range, window_hours: "72" });
    if (state.reportDecisionTime) params.set("decision_time", state.reportDecisionTime);
    const data = await api(`/api/v1/stocks/${encodeURIComponent(state.symbol)}/fusion?${params}`);
    if (token !== fusionToken) return;
    state.fusion = data;
    renderFusion(data);
  } catch (error) {
    if (token !== fusionToken) return;
    state.fusion = null;
    fusionSummary.hidden = true;
    fusionCards.hidden = true;
    fusionContrib.hidden = true;
    fusionDebate.hidden = true;
    fusionGraphPanel.hidden = true;
    fusionMl.hidden = true;
    fusionBody.hidden = true;
    fusionDownload.hidden = true;
    fusionStatus.className = "fusion-status is-error";
    fusionStatus.textContent = error.message || "融合研判生成失败，请稍后重试。";
  } finally {
    if (token === fusionToken) fusionButton.disabled = false;
  }
}

function downloadFusion() {
  const data = state.fusion;
  if (!data) return;
  const stamp = String(data.decision_time || "").replace(/[^0-9]/g, "");
  const blob = new Blob([data.markdown || ""], { type: "text/markdown;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `${data.symbol}_fusion_${stamp}.md`;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

function scrollToHashTarget() {
  if (!location.hash) return;
  const target = document.querySelector(location.hash);
  if (target) target.scrollIntoView({ block: "start" });
}

function resetAlignment() {
  alignmentToken += 1;
  state.alignment = null;
  alignmentStatus.className = "alignment-status";
  alignmentStatus.textContent = "正在准备对齐时间线…";
  alignmentRefresh.disabled = false;
  alignmentMeta.replaceChildren();
  alignmentMeta.hidden = true;
  alignmentBody.hidden = true;
  alignmentCards.replaceChildren();
  alignmentSeries.replaceChildren();
  alignmentRows.replaceChildren();
  alignmentChartTip.hidden = true;
  alignmentChartMeta = null;
}

function alignmentCard(title, text) {
  const card = document.createElement("div");
  card.className = "alignment-card";
  const heading = document.createElement("h3");
  heading.textContent = title;
  const paragraph = document.createElement("p");
  paragraph.textContent = text;
  card.append(heading, paragraph);
  return card;
}

function renderAlignment(data) {
  const modeLabel = data.mode === "historical" ? "历史回看" : "当前快照";
  alignmentStatus.className = "alignment-status";
  alignmentStatus.textContent = `已加载 · decision_time ${data.decision_time} · ${modeLabel} · 新闻纳入 ${data.counts.included} / 剔除 ${data.counts.excluded}（全部 ${data.counts.all}）`;
  const chips = [
    reportChip(`决策时刻 ${data.decision_time}`),
    reportChip(modeLabel),
    reportChip(`窗口 ${data.window_hours} 小时`),
    reportChip(`纳入 ${data.counts.included} / 剔除 ${data.counts.excluded}`),
    reportChip(data.kit.used_in_conclusion ? "KiT 已对齐" : "KiT 未对齐", data.kit.used_in_conclusion ? "" : "warn"),
  ];
  alignmentMeta.replaceChildren(...chips);
  alignmentMeta.hidden = false;

  const tech = data.technical;
  const maText = [tech.ma5, tech.ma20, tech.ma60]
    .map((value) => (value == null ? "—" : fmt(value)))
    .join(" / ");
  alignmentCards.replaceChildren(
    alignmentCard(
      "盘面侧 · 技术指标",
      `${tech.bias}（信号 ${fmtSigned(tech.score)}） · as_of ${tech.as_of} · MA5/20/60 ${maText}`,
    ),
    alignmentCard(
      "KiT 多路径",
      data.kit.used_in_conclusion && data.kit.case
        ? `${data.kit.case.symbol} / ${data.kit.case.period} / ${data.kit.case.decision_time} · K=${data.kit.case.k_paths} · `
          + `中位 ${fmtPct(data.kit.case.metrics.median_return, 1, true)} · 上涨路径 ${fmtPct(data.kit.case.metrics.up_path_share, 1)} · `
          + `${data.kit.case.in_sample ? "样本内" : "样本外"}`
        : (data.kit.reason || "当前没有可对齐的 KiT 结果。"),
    ),
    alignmentCard(
      "新闻情绪窗口",
      `样本 ${data.sentiment.sample_count} 条 · 指数 ${fmtSigned(data.sentiment.score)}（`
        + `${SENTIMENT_LABELS[data.sentiment.label] || data.sentiment.label}） · `
        + `偏多 ${data.sentiment.bullish} / 偏空 ${data.sentiment.bearish} / 中性 ${data.sentiment.neutral} · `
        + `利好事件 ${data.sentiment.positive_events} / 利空事件 ${data.sentiment.negative_events}`,
    ),
  );

  alignmentSeries.replaceChildren();
  const seriesTitle = document.createElement("span");
  seriesTitle.className = "alignment-series-title";
  seriesTitle.textContent = "情绪指数历史（按日）";
  alignmentSeries.append(seriesTitle);
  if (!data.sentiment_series?.length) {
    const empty = document.createElement("span");
    empty.className = "alignment-reason";
    empty.textContent = "暂无历史序列";
    alignmentSeries.append(empty);
  } else {
    const series = data.sentiment_series.slice(-14);
    for (const item of series) {
      const chip = document.createElement("span");
      chip.className = `sentiment-badge is-${item.label}`;
      chip.textContent = `${String(item.date).slice(5)} ${fmtSigned(item.score)}`;
      chip.title = `${item.sample_count} 条样本 · 利好事件 ${item.positive_events} / 利空事件 ${item.negative_events}`;
      alignmentSeries.append(chip);
    }
  }

  alignmentRows.replaceChildren();
  for (const row of data.rows) {
    const tr = document.createElement("tr");
    if (!row.included) tr.className = "is-excluded";
    const time = document.createElement("td");
    time.textContent = row.time || "—";
    const kind = document.createElement("td");
    kind.textContent = row.type || "新闻";
    const title = document.createElement("td");
    title.append(intelArticleLink(row));
    const dailyReturn = document.createElement("td");
    if (row.daily_return_percent == null) {
      dailyReturn.textContent = "—";
    } else {
      const returnText = document.createElement("span");
      returnText.className = direction(row.daily_return_percent);
      returnText.textContent = `${fmtSigned(row.daily_return_percent)}%`;
      dailyReturn.append(returnText);
      dailyReturn.title = "新闻发布当日的日线涨跌（仅作新闻—盘面关联背景，不进入联合结论）";
    }
    const sentimentCell = document.createElement("td");
    const sentimentWrap = document.createElement("div");
    sentimentWrap.className = "alignment-sentiment";
    const label = row.sentiment_label || "neutral";
    const badge = document.createElement("span");
    badge.className = `sentiment-badge is-${label}`;
    badge.textContent = `${SENTIMENT_LABELS[label] || label} ${fmtSigned(row.sentiment_score ?? 0)}`;
    sentimentWrap.append(badge);
    for (const event of (row.events || []).slice(0, 4)) {
      const chip = document.createElement("span");
      chip.className = `event-chip is-${event.polarity || "neutral"}`;
      chip.textContent = event.type || "事件";
      chip.title = event.evidence || "";
      sentimentWrap.append(chip);
    }
    sentimentCell.append(sentimentWrap);
    const included = document.createElement("td");
    const includeBadge = document.createElement("span");
    includeBadge.className = `alignment-include ${row.included ? "is-included" : "is-excluded"}`;
    includeBadge.textContent = row.included ? "纳入" : "剔除";
    const reason = document.createElement("p");
    reason.className = "alignment-reason";
    reason.textContent = row.reason || "";
    included.append(includeBadge, reason);
    tr.append(time, kind, title, dailyReturn, sentimentCell, included);
    alignmentRows.append(tr);
  }
  alignmentBody.hidden = false;
  requestAnimationFrame(drawAlignmentChart);
}

async function loadAlignment() {
  if (!state.symbol) return;
  const token = ++alignmentToken;
  alignmentRefresh.disabled = true;
  alignmentStatus.className = "alignment-status";
  alignmentStatus.textContent = `正在加载 ${state.symbol} 的对齐时间线…`;
  try {
    const params = new URLSearchParams({
      period: state.period,
      range: state.range,
      window_hours: "72",
    });
    if (state.reportDecisionTime) params.set("decision_time", state.reportDecisionTime);
    const data = await api(`/api/v1/stocks/${encodeURIComponent(state.symbol)}/alignment?${params}`);
    if (token !== alignmentToken) return;
    state.alignment = data;
    renderAlignment(data);
  } catch (error) {
    if (token !== alignmentToken) return;
    state.alignment = null;
    alignmentMeta.hidden = true;
    alignmentBody.hidden = true;
    alignmentChartTip.hidden = true;
    alignmentChartMeta = null;
    alignmentStatus.className = "alignment-status is-error";
    alignmentStatus.textContent = error.message || "对齐时间线加载失败。";
  } finally {
    if (token === alignmentToken) alignmentRefresh.disabled = false;
  }
}

function alignmentEventTone(events) {
  let score = 0;
  let count = 0;
  for (const event of events || []) {
    const value = Number(event.sentiment_score);
    if (Number.isFinite(value)) {
      score += value;
      count += 1;
    }
  }
  if (!count) return "neutral";
  const average = score / count;
  if (average >= 0.15) return "bullish";
  if (average <= -0.15) return "bearish";
  return "neutral";
}

function drawAlignmentChart() {
  if (!alignmentChartCanvas) return;
  const wrap = alignmentChartCanvas.parentElement;
  const width = wrap.clientWidth;
  const height = wrap.clientHeight;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  alignmentChartCanvas.width = Math.max(1, Math.floor(width * dpr));
  alignmentChartCanvas.height = Math.max(1, Math.floor(height * dpr));
  const ctx = alignmentChartCanvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = "#0e1218";
  ctx.fillRect(0, 0, width, height);
  alignmentChartMeta = null;
  alignmentChartTip.hidden = true;
  const series = state.alignment?.market_series || [];
  if (!series.length || width < 80 || height < 80) {
    if (width >= 80 && height >= 80) {
      ctx.fillStyle = COLOR.flat;
      ctx.font = "14px Segoe UI, Microsoft YaHei, sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText("暂无日线序列", width / 2, height / 2);
    }
    return;
  }
  const closes = series.map((point) => Number(point.close));
  let min = Math.min(...closes);
  let max = Math.max(...closes);
  const span = max - min || Math.max(Math.abs(max) * 0.01, 1);
  min -= span * 0.08;
  max += span * 0.08;
  const pad = { l: 56, r: 16, t: 18, b: 28 };
  const plotW = width - pad.l - pad.r;
  const plotH = height - pad.t - pad.b;
  const x = (index) => pad.l + (series.length === 1 ? plotW / 2 : (index / (series.length - 1)) * plotW);
  const y = (value) => pad.t + ((max - value) / (max - min)) * plotH;
  alignmentChartMeta = { series, pad, plotW, plotH, width, height, x, y };
  ctx.font = "11px Consolas, Microsoft YaHei, monospace";
  ctx.textBaseline = "middle";
  for (let i = 0; i <= 4; i += 1) {
    const value = min + ((max - min) * i) / 4;
    const gridY = y(value);
    ctx.strokeStyle = "rgba(255, 255, 255, 0.06)";
    ctx.beginPath();
    ctx.moveTo(pad.l, gridY);
    ctx.lineTo(width - pad.r, gridY);
    ctx.stroke();
    ctx.fillStyle = COLOR.flat;
    ctx.textAlign = "right";
    ctx.fillText(fmt(value), pad.l - 8, gridY);
  }
  const tickCount = Math.min(5, series.length);
  for (let i = 0; i < tickCount; i += 1) {
    const index = tickCount === 1 ? 0 : Math.round(((series.length - 1) * i) / (tickCount - 1));
    const label = series[index].date.slice(5);
    ctx.fillStyle = COLOR.flat;
    ctx.textAlign = i === 0 ? "left" : (i === tickCount - 1 ? "right" : "center");
    ctx.fillText(label, x(index), height - pad.b + 15);
  }
  for (let index = 0; index < series.length; index += 1) {
    const events = series[index].events || [];
    if (!events.length) continue;
    const tone = alignmentEventTone(events);
    const color = tone === "bullish" ? COLOR.up : (tone === "bearish" ? COLOR.down : COLOR.flat);
    ctx.save();
    ctx.globalAlpha = 0.34;
    ctx.strokeStyle = color;
    ctx.setLineDash([2, 4]);
    ctx.beginPath();
    ctx.moveTo(x(index), pad.t);
    ctx.lineTo(x(index), height - pad.b);
    ctx.stroke();
    ctx.restore();
  }
  ctx.beginPath();
  series.forEach((point, index) => {
    const cx = x(index);
    const cy = y(closes[index]);
    if (index === 0) ctx.moveTo(cx, cy);
    else ctx.lineTo(cx, cy);
  });
  ctx.strokeStyle = "#e2b15a";
  ctx.lineWidth = 1.6;
  ctx.stroke();
  for (let index = 0; index < series.length; index += 1) {
    const events = series[index].events || [];
    if (!events.length) continue;
    const tone = alignmentEventTone(events);
    const color = tone === "bullish" ? COLOR.up : (tone === "bearish" ? COLOR.down : COLOR.flat);
    ctx.beginPath();
    ctx.arc(x(index), y(closes[index]), 5.2, 0, Math.PI * 2);
    ctx.fillStyle = color;
    ctx.fill();
    ctx.strokeStyle = "#0e1218";
    ctx.lineWidth = 1.5;
    ctx.stroke();
  }
}

function showAlignmentChartTip(event) {
  const meta = alignmentChartMeta;
  if (!meta) return;
  const rect = alignmentChartCanvas.getBoundingClientRect();
  const mouseX = event.clientX - rect.left;
  if (mouseX < meta.pad.l - 12 || mouseX > meta.width - meta.pad.r + 12) {
    alignmentChartTip.hidden = true;
    return;
  }
  const ratio = meta.series.length > 1
    ? (mouseX - meta.pad.l) / meta.plotW
    : 0;
  const index = Math.max(0, Math.min(meta.series.length - 1, Math.round(ratio * (meta.series.length - 1))));
  const point = meta.series[index];
  alignmentChartTip.replaceChildren();
  const heading = document.createElement("strong");
  heading.textContent = point.date;
  const priceLine = document.createElement("div");
  priceLine.className = "tip-line";
  const change = point.change_percent == null ? "—" : `${fmtSigned(point.change_percent)}%`;
  priceLine.textContent = `收盘 ${fmt(point.close)} · 当日 ${change}`;
  alignmentChartTip.append(heading, priceLine);
  const events = point.events || [];
  for (const item of events.slice(0, 3)) {
    const line = document.createElement("div");
    line.className = "tip-event";
    const label = SENTIMENT_LABELS[item.sentiment_label] || item.sentiment_label || "";
    line.textContent = `· ${label ? `[${label}] ` : ""}${item.title || "新闻"}`;
    alignmentChartTip.append(line);
  }
  if (events.length > 3) {
    const more = document.createElement("div");
    more.className = "tip-event";
    more.textContent = `另有 ${events.length - 3} 条新闻`;
    alignmentChartTip.append(more);
  }
  alignmentChartTip.hidden = false;
  const tipWidth = alignmentChartTip.offsetWidth || 240;
  const left = Math.min(Math.max(8, mouseX + 12), Math.max(8, meta.width - tipWidth - 8));
  alignmentChartTip.style.left = `${left}px`;
  alignmentChartTip.style.top = "12px";
}

function addKitMetric(label, value) {
  const row = document.createElement("div");
  const dt = document.createElement("dt");
  dt.textContent = label;
  const dd = document.createElement("dd");
  dd.textContent = value;
  row.append(dt, dd);
  kitMetrics.append(row);
}

function kitQuantile(sortedValues, quantile) {
  const position = (sortedValues.length - 1) * quantile;
  const lower = Math.floor(position);
  const upper = Math.ceil(position);
  if (lower === upper) return sortedValues[lower];
  return sortedValues[lower] + (position - lower) * (sortedValues[upper] - sortedValues[lower]);
}

function drawKitChart() {
  const wrap = kitCanvas.parentElement;
  const width = wrap.clientWidth;
  const height = wrap.clientHeight;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  kitCanvas.width = Math.max(1, Math.floor(width * dpr));
  kitCanvas.height = Math.max(1, Math.floor(height * dpr));
  const ctx = kitCanvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = "#0e1218";
  ctx.fillRect(0, 0, width, height);
  const data = state.kit;
  if (!data || !Array.isArray(data.paths) || !data.paths.length || width < 40 || height < 40) {
    ctx.fillStyle = COLOR.flat;
    ctx.font = "14px Segoe UI, Microsoft YaHei, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(width < 40 ? "" : "暂无 KiT 预计算结果", width / 2, height / 2);
    return;
  }

  const paths = data.paths;
  const horizon = paths[0].length;
  const anchor = Number(data.anchor_close);
  const allValues = [anchor].concat(...paths.map((values) => values.map(Number)));
  let min = Math.min(...allValues);
  let max = Math.max(...allValues);
  const span = max - min || 1;
  min -= span * 0.08;
  max += span * 0.08;
  const pad = { l: 58, r: 16, t: 16, b: 28 };
  const plotW = width - pad.l - pad.r;
  const plotH = height - pad.t - pad.b;
  const x = (index) => pad.l + (index / horizon) * plotW;
  const y = (value) => pad.t + ((max - value) / (max - min)) * plotH;

  ctx.strokeStyle = "rgba(255,255,255,0.06)";
  ctx.lineWidth = 1;
  ctx.font = "11px Consolas, Cascadia Mono, Microsoft YaHei, monospace";
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (let step = 0; step <= 4; step += 1) {
    const value = max - ((max - min) * step) / 4;
    const yy = y(value);
    ctx.beginPath();
    ctx.moveTo(pad.l, yy);
    ctx.lineTo(width - pad.r, yy);
    ctx.stroke();
    ctx.fillStyle = COLOR.flat;
    ctx.fillText(fmt(value), pad.l - 8, yy);
  }

  const q05 = [anchor];
  const q50 = [anchor];
  const q95 = [anchor];
  for (let index = 0; index < horizon; index += 1) {
    const values = paths.map((path) => Number(path[index])).sort((a, b) => a - b);
    q05.push(kitQuantile(values, 0.05));
    q50.push(kitQuantile(values, 0.5));
    q95.push(kitQuantile(values, 0.95));
  }
  ctx.beginPath();
  q95.forEach((value, index) => {
    if (index === 0) ctx.moveTo(x(index), y(value));
    else ctx.lineTo(x(index), y(value));
  });
  for (let index = horizon; index >= 0; index -= 1) {
    ctx.lineTo(x(index), y(q05[index]));
  }
  ctx.closePath();
  ctx.fillStyle = "rgba(88,166,255,0.10)";
  ctx.fill();

  ctx.strokeStyle = "rgba(88,166,255,0.30)";
  ctx.lineWidth = 1;
  for (const path of paths) {
    ctx.beginPath();
    ctx.moveTo(x(0), y(anchor));
    path.forEach((value, index) => {
      ctx.lineTo(x(index + 1), y(Number(value)));
    });
    ctx.stroke();
  }

  ctx.strokeStyle = "#e2b15a";
  ctx.lineWidth = 1.8;
  ctx.setLineDash([5, 4]);
  ctx.beginPath();
  q50.forEach((value, index) => {
    if (index === 0) ctx.moveTo(x(index), y(value));
    else ctx.lineTo(x(index), y(value));
  });
  ctx.stroke();
  ctx.setLineDash([]);

  ctx.fillStyle = "#c8cdd8";
  ctx.beginPath();
  ctx.arc(x(0), y(anchor), 3.2, 0, Math.PI * 2);
  ctx.fill();

  const ticks = [0, Math.round(horizon / 2), horizon];
  ctx.fillStyle = COLOR.flat;
  ctx.font = "11px Consolas, Cascadia Mono, Microsoft YaHei, monospace";
  ctx.textBaseline = "alphabetic";
  for (const index of ticks) {
    const text = index === 0
      ? String(data.anchor || "").slice(5, 16)
      : String((data.prediction_timestamps || [])[index - 1] || "").slice(5, 16);
    ctx.textAlign = index === 0 ? "left" : index === horizon ? "right" : "center";
    ctx.fillText(text, x(index), height - 8);
  }
}

function renderKitDemo(data) {
  state.kit = data;
  kitSection.dataset.state = "ready";
  setText(
    kitMeta,
    `${data.symbol} · ${data.period} · anchor ${data.decision_time} · ${data.model?.name || "KiT"} · ${data.k_paths} 条路径`,
  );
  kitMetrics.replaceChildren();
  const metrics = data.metrics;
  addKitMetric("锚点收盘", fmt(data.anchor_close));
  addKitMetric("中位收益", fmtPct(metrics.median_return, 1, true));
  addKitMetric("均值收益", fmtPct(metrics.mean_return, 1, true));
  addKitMetric("上涨路径", fmtPct(metrics.up_path_share));
  addKitMetric("末端价格中位", fmt(metrics.terminal_price_median));
  addKitMetric("末端价格 q05–q95", `${fmt(metrics.price_q05)} ~ ${fmt(metrics.price_q95)}`);
  addKitMetric("收益 q05–q95", `${fmtPct(metrics.return_q05, 1, true)} ~ ${fmtPct(metrics.return_q95, 1, true)}`);
  addKitMetric("末端离散度", fmtPct(metrics.return_std, 2));
  addKitMetric("路径内波动", fmtPct(metrics.within_path_volatility, 2));
  addKitMetric("路径数", `${metrics.path_count} 条`);
  const inSample = Boolean(data.model && data.model.in_sample);
  if (inSample) {
    kitWarning.hidden = false;
    setText(
      kitWarning,
      `注意：本案锚点位于模型训练区间内（训练截止 ${data.model.training_cutoff}），仅用于验证推理链路，不能作为样本外预测效果证明。`,
    );
  } else {
    kitWarning.hidden = false;
    setText(
      kitWarning,
      `样本外历史案例：锚点晚于训练截止 ${data.model?.training_cutoff || "—"}；单一案例不足以证明泛化能力。`,
    );
  }
  setText(kitCaseBadge, `${inSample ? "样本内" : "样本外"} / 预计算 / 非实时`);
  kitAlignedLink.hidden = inSample;
  if (inSample) {
    kitAlignedLink.removeAttribute("href");
  } else {
    const query = new URLSearchParams({
      symbol: data.symbol,
      period: data.period,
      range: data.period === "1d" ? "3M" : "1M",
      decision_time: data.decision_time,
      report: "1",
      kit: state.kitCase,
    });
    kitAlignedLink.href = `/?${query}`;
  }
  setText(kitStatus, "预计算结果已加载；页面仅读取 JSON，不触发推理。");
  if (data.model && data.model.code_commit) {
    setText(
      kitMethod,
      `官方 eval/infer_for_pred.py 固定案例；checkpoint ${data.model.checkpoint}；`
      + `K=${data.k_paths}、${data.steps} 步、seed ${data.seed}、${data.precision || "精度未标注"}；`
      + `设备 ${data.device || "未标注"}（${data.computed_on || "预计算"}）；生成于 ${data.generated_at || "未记录"}；`
      + `KiT 代码版本 ${data.model.code_commit}。`,
    );
  } else {
    setText(
      kitMethod,
      `官方 eval/infer_for_pred.py 固定案例；checkpoint ${data.model?.checkpoint || "未标注"}；`
      + `K=${data.k_paths}、${data.steps} 步、seed ${data.seed}。`,
    );
  }
  drawKitChart();
}

async function loadKitDemo() {
  try {
    const query = state.kitCase === "oos" ? "?case=oos" : "";
    const data = await api(`/api/v1/kit/demo${query}`);
    renderKitDemo(data);
  } catch (error) {
    state.kit = null;
    kitSection.dataset.state = "error";
    setText(kitMeta, "固定案例结果暂不可用");
    kitMetrics.replaceChildren();
    kitWarning.hidden = true;
    setText(kitWarning, "");
    setText(kitStatus, error.message || "读取 KiT 固定案例失败。");
    setText(kitMethod, "未读取到预计算结果。");
    drawKitChart();
  }
}

intelForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (intelFetchButton.disabled) return;
  const query = intelQueryFrom(intelInput.value);
  if (!query) {
    intelMeta.textContent = "请输入股票代码或关键词。";
    return;
  }
  setIntelQuery(query);
  intelInput.value = query;
  ++intelToken;
  const snapshot = intelSnapshot.checked;
  intelFetchButton.disabled = true;
  intelMeta.textContent = snapshot ? `正在读取 ${query} 的本地快照…` : `正在抓取 ${query} 的新闻与公告…`;
  try {
    const result = await api("/api/intel/fetch", {
      method: "POST",
      body: { query, snapshot },
    });
    if (query !== state.intelQuery) return;
    state.lastFetch = result;
    await loadIntel();
  } catch (error) {
    if (query !== state.intelQuery) return;
    intelMeta.textContent = error.message || "抓取失败，请稍后重试。";
  } finally {
    intelFetchButton.disabled = false;
  }
});

intelRawToggle.addEventListener("change", () => {
  state.intelShowRaw = intelRawToggle.checked;
  renderIntel();
});

intelSourceButtons.forEach((button) => {
  button.addEventListener("click", () => {
    if (button.dataset.intelSource === state.intelSource) return;
    state.intelSource = button.dataset.intelSource;
    intelSourceButtons.forEach((node) => {
      node.setAttribute("aria-pressed", String(node === button));
    });
    loadIntel();
  });
});

intelScope.addEventListener("change", () => {
  state.intelScope = intelScope.value;
  loadIntel();
});

intelSortButtons.forEach((button) => {
  button.addEventListener("click", () => {
    if (button.dataset.intelSort === state.intelSort) return;
    state.intelSort = button.dataset.intelSort;
    intelSortButtons.forEach((node) => {
      node.setAttribute("aria-pressed", String(node === button));
    });
    loadIntel();
  });
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const chosen = suggestions.hidden ? null : suggestions.querySelector("button.is-active");
  if (chosen && chosen.dataset.symbol) {
    hideSuggestions();
    await loadSymbol(chosen.dataset.symbol);
    return;
  }
  try {
    const symbol = await resolveInput(input.value);
    if (symbol) {
      hideSuggestions();
      await loadSymbol(symbol);
    }
  } catch (error) {
    showBanner(error.message || "行情服务暂时不可用，请重试。", { retry: true });
  }
});

input.addEventListener("compositionstart", () => {
  state.composing = true;
});

input.addEventListener("compositionend", () => {
  state.composing = false;
  window.clearTimeout(suggestTimer);
  suggestTimer = window.setTimeout(() => refreshSuggestions(input.value), 0);
});

input.addEventListener("input", () => {
  if (state.composing) return;
  window.clearTimeout(suggestTimer);
  suggestTimer = window.setTimeout(() => refreshSuggestions(input.value), 160);
});

input.addEventListener("focus", () => {
  if (!suggestions.hidden) return;
  refreshSuggestions(input.value);
});

input.addEventListener("keydown", (event) => {
  const options = [...suggestions.querySelectorAll("button")];
  if (event.key === "Escape") {
    hideSuggestions();
    return;
  }
  if (suggestions.hidden || !options.length) return;
  if (event.key === "ArrowDown") {
    event.preventDefault();
    suggestIndex = (suggestIndex + 1) % options.length;
    markSuggest();
  } else if (event.key === "ArrowUp") {
    event.preventDefault();
    suggestIndex = (suggestIndex - 1 + options.length) % options.length;
    markSuggest();
  } else if (event.key === "Enter" && suggestIndex >= 0) {
    event.preventDefault();
    const symbol = options[suggestIndex].dataset.symbol;
    hideSuggestions();
    loadSymbol(symbol);
  }
});

input.addEventListener("blur", () => {
  window.setTimeout(() => {
    const next = document.activeElement;
    if (next && (next.closest(".combo") || next.id === "search-button" || next.closest("#banner"))) return;
    hideSuggestions();
  }, 140);
});

document.addEventListener("click", (event) => {
  if (event.target.closest(".combo") || event.target.closest("#search-button") || event.target.closest("#banner")) return;
  hideSuggestions();
});

document.addEventListener("keydown", (event) => {
  if (event.key === "/" && document.activeElement !== input && !event.metaKey && !event.ctrlKey && !event.altKey) {
    event.preventDefault();
    input.focus();
    input.select();
  }
});

rangeButtons.forEach((button) => {
  button.addEventListener("click", () => {
    if (button.dataset.range === state.range || !state.quote) return;
    resetReport();
    resetFusion();
    loadHistory(button.dataset.range);
  });
});

periodButtons.forEach((button) => {
  button.addEventListener("click", async () => {
    if (button.dataset.period === state.period || !state.quote) return;
    resetReport();
    resetFusion();
    state.period = button.dataset.period;
    activeIndex = null;
    syncPeriodButtons();
    syncIndicatorButtons();
    drawChart();
    drawIndicatorChart();
    await loadHistory(state.range);
    syncUrl();
  });
});

indicatorButtons.forEach((button) => {
  button.addEventListener("click", () => {
    if (button.dataset.indicator === state.indicator) return;
    state.indicator = button.dataset.indicator;
    syncIndicatorButtons();
    drawChart();
    drawIndicatorChart();
    syncUrl();
  });
});

viewButtons.forEach((button) => {
  button.addEventListener("click", () => {
    if (button.dataset.view === state.view) return;
    rememberView(button.dataset.view);
  });
});

canvas.addEventListener("pointermove", (event) => {
  if (event.pointerType === "touch") return;
  hoverFromEvent(event);
});

canvas.addEventListener("pointerdown", hoverFromEvent);

canvas.addEventListener("pointerleave", (event) => {
  if (event.pointerType === "touch") return;
  if (activeIndex == null) return;
  activeIndex = null;
  drawChart();
});

reportButton.addEventListener("click", loadReport);
reportDownload.addEventListener("click", downloadReport);
fusionButton.addEventListener("click", loadFusion);
fusionDownload.addEventListener("click", downloadFusion);
alignmentRefresh.addEventListener("click", loadAlignment);
alignmentChartCanvas.addEventListener("mousemove", showAlignmentChartTip);
alignmentChartCanvas.addEventListener("mouseleave", () => {
  alignmentChartTip.hidden = true;
});
kitCaseSelect.addEventListener("change", () => {
  state.kitCase = kitCaseSelect.value === "oos" ? "oos" : "baseline";
  loadKitDemo();
});

  if ("ResizeObserver" in window) {
  const observer = new ResizeObserver(() => drawChart());
  observer.observe(canvas.parentElement);
  const indicatorObserver = new ResizeObserver(() => drawIndicatorChart());
  indicatorObserver.observe(indicatorWrap);
  const kitObserver = new ResizeObserver(() => drawKitChart());
  kitObserver.observe(kitCanvas.parentElement);
  const alignmentObserver = new ResizeObserver(() => drawAlignmentChart());
  alignmentObserver.observe(alignmentChartCanvas.parentElement);
} else {
  window.addEventListener("resize", () => {
    drawChart();
    drawIndicatorChart();
    drawKitChart();
    drawAlignmentChart();
  });
}

const params = new URLSearchParams(location.search);
state.range = ["1M", "3M", "6M"].includes(params.get("range")) ? params.get("range") : "3M";
state.period = ["1d", "30m"].includes(params.get("period")) ? params.get("period") : "1d";
state.indicator = ["macd", "rsi", "boll"].includes(params.get("indicator")) ? params.get("indicator") : "macd";
state.view = readView();
state.kitCase = params.get("kit") === "oos" ? "oos" : "baseline";
kitCaseSelect.value = state.kitCase;
syncRangeButtons();
syncViewButtons();
syncPeriodButtons();
syncIndicatorButtons();
checkHealth();
loadShortcuts();
loadBoard();
renderIntel();
loadKitDemo();
loadSymbol(params.get("symbol") || DEFAULT_SYMBOL).then(() => {
  state.reportDecisionTime = params.get("decision_time") || "";
  if (!state.quote) return;
  const wantsReport = params.get("report") === "1";
  const wantsFusion = params.get("fusion") === "1";
  if (!wantsReport && !wantsFusion) return;
  loadAlignment();
  if (wantsReport) loadReport().then(scrollToHashTarget);
  if (wantsFusion) loadFusion().then(scrollToHashTarget);
});
