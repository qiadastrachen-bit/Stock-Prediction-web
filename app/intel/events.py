"""按查询标的判断消息相关性，并聚合同一事件的报道。"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from difflib import SequenceMatcher

from app.intel.cleaner import CHINA_TZ, extract_stock_code
from app.market_data import INSTRUMENTS

SCOPE_LABELS = {"stock": "个股", "industry": "行业", "market": "大盘", "unknown": "范围待判"}
RELATION_LABELS = {
    "direct": "标题直接相关", "notice": "公告标的", "mention": "文本提及", "retrieved": "搜索匹配",
}
_NAMES = {item.symbol[2:]: item.name for item in INSTRUMENTS if item.kind == "stock"}
_ALIASES = {"600519": ("茅台",)}
_NAME_TO_CODE = {name: code for code, name in _NAMES.items()}
_NAME_TO_CODE.update({name: code for code, aliases in _ALIASES.items() for name in aliases})
_INDUSTRY = re.compile(r"行业|板块|概念|产业链|赛道|食品饮料|酒业")
_MARKET = re.compile(r"沪深两市|全市场|大盘|上证指数|深证成指|沪指|深成指|a股(?:集体|普涨|普跌|收盘|指数)|(?:盘前|盘中|盘后).*交易|[0-9]+只(?:个)?股|[0-9]+股")
_HEADLINE_NUMBERS = re.compile(r"\d+(?:\.\d+)?")
_FINANCIAL_FIGURES = re.compile(r"(\d+(?:[.,]\d+)*(?:亿元|万元|元/股|元每股|亿股|万股|元|%))")
_HEADLINE_CHANGES = re.compile(r"不再|终止|取消|否认|澄清|更正|拟|正式|离任|辞任|减持|增持|预亏|扭亏|下调|上调|流入|流出")
_EVENT_WINDOW = timedelta(days=3)


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def _compact(text: str) -> str:
    return "".join(char for char in _fold(text) if char.isalnum())


def stock_code_for_query(query: str) -> str | None:
    return extract_stock_code(query) or _NAME_TO_CODE.get(_fold(query))


def _terms(query: str, stock_code: str | None) -> tuple[str, ...]:
    if stock_code is None:
        return (_fold(query),)
    names = (stock_code, _NAMES.get(stock_code, ""), *_ALIASES.get(stock_code, ()))
    return tuple(_fold(name) for name in names if name)


def _contains(text: str, terms: tuple[str, ...]) -> bool:
    for term in terms:
        if term.isascii():
            if re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text):
                return True
        elif term in text:
            return True
    return False


@dataclass(frozen=True)
class Article:
    item: dict
    published: datetime
    scope: str
    relation: str
    title_key: str
    text_key: str
    numbers: tuple[str, ...]
    changes: frozenset[str]
    figures: frozenset[str]

    @property
    def priority(self) -> int:
        return {"direct": 2, "notice": 2, "mention": 1, "retrieved": 0}[self.relation]


def _analyze(item: dict, terms: tuple[str, ...], query_code: str | None) -> Article:
    title = _fold(item["title"])
    text = _fold(item["clean_content"])
    in_title = _contains(title, terms)
    is_company_notice = item["source"] == "cninfo_ann" and item["stock_code"] == query_code
    industry = _INDUSTRY.search(title)
    market = _MARKET.search(title)
    leads_with_subject = query_code is not None and any(title.startswith(term) for term in terms)
    mentions_a_list = leads_with_subject and re.search(r"等(?:[0-9]+)?(?:只股|股|家|个股)", title)
    if is_company_notice or (leads_with_subject and not mentions_a_list):
        scope = "stock"
    elif industry:
        scope = "industry"
    elif market:
        scope = "market"
    elif query_code and in_title:
        scope = "stock"
    else:
        scope = "unknown"

    if is_company_notice or (in_title and scope not in ("industry", "market")):
        relation = "notice" if is_company_notice and not in_title else "direct"
    elif in_title or _contains(text, terms):
        relation = "mention"
    else:
        relation = "retrieved"

    try:
        published = datetime.strptime(item["published_at"], "%Y-%m-%d %H:%M")
    except ValueError:
        published = datetime.min
    return Article(
        item=item,
        published=published,
        scope=scope,
        relation=relation,
        title_key=_compact(title),
        text_key=_compact(text)[:1000],
        numbers=tuple(_HEADLINE_NUMBERS.findall(title)),
        changes=frozenset(_HEADLINE_CHANGES.findall(title)),
        figures=frozenset(_FINANCIAL_FIGURES.findall(text)),
    )


def _same_event(first: Article, second: Article) -> bool:
    if first.item["content_hash"] == second.item["content_hash"]:
        return True
    if first.published == datetime.min or second.published - first.published > _EVENT_WINDOW:
        return False
    if first.item["url"] == second.item["url"]:
        return True
    if first.priority == 0 or second.priority == 0:
        return False
    if first.numbers and second.numbers and first.numbers != second.numbers:
        return False
    if first.changes != second.changes:
        return False
    if first.figures and second.figures and not (first.figures <= second.figures or second.figures <= first.figures):
        return False
    if min(len(first.text_key), len(second.text_key)) < 36:
        return False
    if first.text_key == second.text_key:
        return True

    body_match = SequenceMatcher(None, first.text_key, second.text_key, autojunk=False)
    overlap = body_match.find_longest_match().size
    if overlap >= 48 and overlap >= 0.86 * max(len(first.text_key), len(second.text_key)):
        return True
    if overlap >= 28 and min(len(first.title_key), len(second.title_key)) >= 12:
        title_match = SequenceMatcher(None, first.title_key, second.title_key, autojunk=False)
        return title_match.ratio() >= 0.78 and body_match.ratio() >= 0.86
    return False


def group_articles(items: list[dict], query: str, sort: str, scope: str, source: str) -> tuple[list[dict], list[dict]]:
    query_code = stock_code_for_query(query)
    terms = _terms(query, query_code)
    articles = [_analyze(item, terms, query_code) for item in items]
    active_by_subject = defaultdict(deque)
    groups = []
    for article in sorted(articles, key=lambda article: (article.published, article.item["id"])):
        active = active_by_subject[article.item["stock_code"]]
        while active and article.published - active[0][0].published > _EVENT_WINDOW:
            active.popleft()
        for group in reversed(active):
            if _same_event(group[0], article):
                group.append(article)
                break
        else:
            group = [article]
            active.append(group)
            groups.append(group)

    now = datetime.now(CHINA_TZ).replace(tzinfo=None)
    recent = now - timedelta(hours=24)
    ranked = []
    for group in groups:
        most_relevant = max(group, key=lambda article: (article.priority, len(article.item["clean_content"])))
        if scope != "all" and scope != most_relevant.scope:
            continue
        visible = [article for article in group if source in ("", "all", article.item["source"])]
        if not visible:
            continue
        main = max(visible, key=lambda article: (article.priority, len(article.item["clean_content"])))
        first = group[0]
        timestamp = first.item["published_at"]
        event = {
            "primary_id": main.item["id"],
            "report_ids": [article.item["id"] for article in visible],
            "first_published_at": timestamp,
            "scope": most_relevant.scope,
            "scope_label": SCOPE_LABELS[most_relevant.scope],
            "relation": main.relation,
            "relation_label": RELATION_LABELS[main.relation],
        }
        # 首次发布决定新鲜度。隔日转载也保留原事件的时间。
        score = most_relevant.priority * 5 + (3 if recent <= first.published <= now else 0)
        rank = (score if sort == "hot" else 0, timestamp, main.item["id"])
        ranked.append((rank, event, [main, *(article for article in visible if article is not main)]))

    ranked.sort(key=lambda entry: entry[0], reverse=True)
    fields = ("id", "stock_code", "source", "title", "raw_content", "clean_content", "url", "published_at")
    publication_list = [
        {key: article.item[key] for key in fields}
        for _, _, group in ranked
        for article in group
    ]
    if sort == "time":
        publication_list.sort(key=lambda item: (item["published_at"], item["id"]), reverse=True)
    return publication_list, [event for _, event, _ in ranked]
