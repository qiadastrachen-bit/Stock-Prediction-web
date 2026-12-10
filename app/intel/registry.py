"""适配器注册表。"""

from __future__ import annotations

from app.intel.adapter import BaseStockAdapter, EastMoneyNewsAdapter
from app.intel.cninfo import CninfoAnnAdapter

ADAPTERS: dict[str, BaseStockAdapter] = {
    "eastmoney_news": EastMoneyNewsAdapter(),
    "cninfo_ann": CninfoAnnAdapter(),
}


def resolve(source: str = "all") -> list[BaseStockAdapter]:
    if source in ("", "all"):
        return list(ADAPTERS.values())
    adapter = ADAPTERS.get(source)
    if not adapter:
        raise ValueError(f"未知来源 {source}，可选：all / eastmoney_news / cninfo_ann")
    return [adapter]
