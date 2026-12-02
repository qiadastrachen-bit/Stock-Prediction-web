"use strict";

const COLOR = { up: "#ff5c61", down: "#2fbf71", flat: "#9aa3b5" };
const DEFAULT_SYMBOL = "SH000001";

const state = {
  symbol: DEFAULT_SYMBOL,
  range: "1M",
  quote: null,
  history: null,
  composing: false,
};

let token = 0;
let chartPlot = null;
let activeIndex = null;
let lastDrawKey = "";
let suggestTimer = 0;
let suggestController = null;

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
const rangeButtons = [...document.querySelectorAll("[data-range]")];

function nextToken() {
  token += 1;
  return token;
}

function isCurrent(id) {
  return id === token;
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

async function api(path) {
  let response;
  try {
    response = await fetch(path, { headers: { Accept: "application/json" } });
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
    node.textContent = mock ? "模拟行情 / DEMO" : `数据来源 ${payload.source || ""}`.trim();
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
    button.addEventListener("click", () => loadSymbol(item.symbol));
    bannerActions.append(button);
  });
}

function setBusy(busy) {
  document.body.classList.toggle("is-loading", busy);
  searchButton.disabled = busy;
  rangeButtons.forEach((button) => {
    button.disabled = busy;
  });
}

function setText(node, value) {
  node.textContent = value;
}

function renderPending(symbol) {
  quoteSection.dataset.state = "loading";
  setText(quoteName, symbol);
  setText(quoteSymbol, "");
  setText(quoteKind, "");
  setText(quoteSession, "正在读取模拟行情");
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
  setText(quoteSession, "没有可展示的模拟报价");
  setText(quotePrice, "—");
  quotePrice.className = "price flat";
  setText(quoteChange, "—");
  quoteChange.className = "change flat";
  [statOpen, statPrev, statHigh, statLow, statVolume, statTime].forEach((node) => setText(node, "—"));
  setText(readout, "暂无走势");
  document.title = "纸带 · 模拟行情终端";
}

function renderQuote(quote) {
  const dir = direction(quote.change);
  quoteSection.dataset.state = "ready";
  setText(quoteName, quote.name);
  setText(quoteSymbol, quote.symbol);
  setText(quoteKind, quote.kind === "index" ? "指数" : "股票");
  setText(quoteSession, `截至 ${fmtClock(quote.updated_at)} · source: ${quote.source}`);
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

function drawChart() {
  const wrap = canvas.parentElement;
  const width = wrap.clientWidth;
  const height = wrap.clientHeight;
  const points = state.history && state.history.points ? state.history.points : [];
  const drawKey = [width, height, state.symbol, state.range, activeIndex, points.length].join(":");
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
  let min = Infinity;
  let max = -Infinity;
  let maxVol = 1;
  points.forEach((point) => {
    min = Math.min(min, point.low);
    max = Math.max(max, point.high);
    maxVol = Math.max(maxVol, point.volume);
  });
  const span = max - min || 1;
  min -= span * 0.08;
  max += span * 0.08;
  const plotW = width - pad.l - pad.r;
  const slot = plotW / points.length;
  const candleW = Math.max(1.5, Math.min(12, slot * 0.62));
  const yPrice = (value) => pad.t + ((max - value) / (max - min)) * priceH;
  const yVol = (value) => volTop + volH - (value / maxVol) * (volH - 4);

  ctx.save();
  ctx.globalAlpha = 0.14;
  ctx.fillStyle = COLOR.up;
  ctx.font = "700 42px Segoe UI, Microsoft YaHei, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText("DEMO", pad.l + plotW / 2, pad.t + priceH / 2);
  ctx.restore();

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

  points.forEach((point, index) => {
    const prev = index > 0 ? points[index - 1] : null;
    const tone = candleTone(point, prev);
    const x = pad.l + slot * index + slot / 2;
    const color = COLOR[tone];
    ctx.strokeStyle = color;
    ctx.fillStyle = color;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x, yPrice(point.high));
    ctx.lineTo(x, yPrice(point.low));
    ctx.stroke();
    const top = yPrice(Math.max(point.open, point.close));
    const bottom = yPrice(Math.min(point.open, point.close));
    ctx.fillRect(x - candleW / 2, top, candleW, Math.max(1, bottom - top));
    ctx.globalAlpha = 0.8;
    ctx.fillRect(x - candleW / 2, yVol(point.volume), candleW, volTop + volH - yVol(point.volume));
    ctx.globalAlpha = 1;
  });

  ctx.fillStyle = COLOR.flat;
  ctx.textAlign = "center";
  ctx.textBaseline = "alphabetic";
  const ticks = [...new Set([0, Math.floor((points.length - 1) / 2), points.length - 1])];
  ticks.forEach((index) => {
    const x = pad.l + slot * index + slot / 2;
    ctx.fillText(points[index].time.slice(5), x, height - 8);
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
  canvas.setAttribute("aria-label", `${state.quote ? state.quote.name : state.symbol} ${state.range} 日K与成交量，模拟数据`);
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

function syncUrl() {
  const url = new URL(location.href);
  url.searchParams.set("symbol", state.symbol);
  url.searchParams.set("range", state.range);
  history.replaceState(null, "", url);
}

function markActiveChip(symbol) {
  document.querySelectorAll(".chip").forEach((chip) => {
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
    showBanner("匹配到多个演示标的，请从列表中选择。", { warn: true });
    return null;
  }
  return upper;
}

async function loadHistory(range) {
  const current = nextToken();
  const previous = state.range;
  state.range = range;
  syncRangeButtons();
  setBusy(true);
  statusNode.textContent = `正在读取 ${state.symbol} ${range} …`;
  try {
    const history = await api(`/api/v1/stocks/${encodeURIComponent(state.symbol)}/history?range=${encodeURIComponent(range)}`);
    if (!isCurrent(current)) return;
    state.history = history;
    activeIndex = null;
    drawChart();
    syncUrl();
    statusNode.textContent = "";
    if (state.quote && !consistent(state.quote, history)) {
      showBanner("报价和 K 线不是同一份数据，请重试。", { retry: true });
    } else {
      clearBanner();
    }
  } catch (error) {
    if (!isCurrent(current)) return;
    state.range = previous;
    syncRangeButtons();
    statusNode.textContent = "";
    showBanner(error.message, { retry: true, warn: error.kind === "not_found" });
  } finally {
    if (isCurrent(current)) setBusy(false);
  }
}

async function loadSymbol(symbol) {
  const code = String(symbol || "").trim().toUpperCase();
  if (!code) return;
  const current = nextToken();
  state.symbol = code;
  input.value = code;
  activeIndex = null;
  setBusy(true);
  clearBanner();
  statusNode.textContent = `正在读取 ${code} …`;
  renderPending(code);
  markActiveChip(code);
  try {
    const [quote, history] = await Promise.all([
      api(`/api/v1/stocks/${encodeURIComponent(code)}/quote`),
      api(`/api/v1/stocks/${encodeURIComponent(code)}/history?range=${encodeURIComponent(state.range)}`),
    ]);
    if (!isCurrent(current)) return;
    state.quote = quote;
    state.history = history;
    state.symbol = quote.symbol;
    input.value = quote.symbol;
    renderQuote(quote);
    drawChart();
    syncUrl();
    statusNode.textContent = "";
    if (!consistent(quote, history)) {
      showBanner("报价和 K 线不是同一份数据，请重试。", { retry: true });
    }
  } catch (error) {
    if (!isCurrent(current)) return;
    state.quote = null;
    state.history = null;
    renderEmpty(code);
    drawChart();
    statusNode.textContent = "";
    const symbols = error.detail && Array.isArray(error.detail.supported) ? error.detail.supported : [];
    showBanner(error.message, {
      retry: error.kind !== "not_found",
      symbols,
      warn: error.kind === "not_found",
    });
  } finally {
    if (isCurrent(current)) setBusy(false);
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

async function loadShortcuts() {
  try {
    const data = await api("/api/v1/stocks/search?q=");
    renderChips(data.results || []);
    applySource(data);
  } catch {
    shortcuts.replaceChildren();
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  hideSuggestions();
  try {
    const symbol = await resolveInput(input.value);
    if (symbol) await loadSymbol(symbol);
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
  if (event.key === "Escape") hideSuggestions();
});

input.addEventListener("blur", () => {
  window.setTimeout(hideSuggestions, 140);
});

document.addEventListener("click", (event) => {
  if (!event.target.closest(".combo")) hideSuggestions();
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
    loadHistory(button.dataset.range);
  });
});

canvas.addEventListener("pointermove", (event) => {
  if (event.pointerType === "touch") return;
  hoverFromEvent(event);
});

canvas.addEventListener("pointerdown", hoverFromEvent);

canvas.addEventListener("pointerleave", () => {
  if (activeIndex == null) return;
  activeIndex = null;
  drawChart();
});

if ("ResizeObserver" in window) {
  const observer = new ResizeObserver(() => drawChart());
  observer.observe(canvas.parentElement);
} else {
  window.addEventListener("resize", () => drawChart());
}

const params = new URLSearchParams(location.search);
state.range = params.get("range") === "3M" ? "3M" : "1M";
syncRangeButtons();
checkHealth();
loadShortcuts();
loadSymbol(params.get("symbol") || DEFAULT_SYMBOL);
