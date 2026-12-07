import asyncio
from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Any

import httpx

from limo.config import address


class ProviderError(Exception):
    """Safe user-visible provider error, without URLs, bodies or credentials."""


@dataclass(frozen=True)
class Scan:
    items: list[dict[str, Any]]
    scanned: int
    complete: bool


def ton_price(item: dict) -> Decimal | None:
    price = (item.get("sale") or {}).get("price") or {}
    # Currency type, not a token's arbitrary display name, defines native TON.
    if price.get("currency_type") != "native" or price.get("decimals") != 9:
        return None
    value = price.get("value")
    if not isinstance(value, str) or not value.isascii() or not value.isdigit():
        return None
    if len(value) > 30:
        return None
    with localcontext() as context:
        context.prec = 40
        return Decimal(value) / Decimal(1_000_000_000)


def cheapest(items: list[dict], maximum: Decimal | None = None, query: str = "") -> list[dict]:
    result = []
    for item in items:
        if not item.get("verified") or item.get("trust") == "blacklist":
            continue
        price = ton_price(item)
        metadata = item.get("metadata") or {}
        haystack = f"{metadata.get('name', '')} {item.get('index', '')}".casefold()
        attributes = metadata.get("attributes") or []
        for attr in attributes:
            if isinstance(attr, dict):
                haystack += f" {attr.get('trait_type', '')} {attr.get('value', '')}".casefold()
        if price is not None and (maximum is None or price <= maximum):
            if query.casefold() in haystack:
                result.append(item)
    return sorted(result, key=lambda item: (ton_price(item), item["address"]))


class TonAPI:
    def __init__(self, client: httpx.AsyncClient, token: str = ""):
        self.client = client
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}
        self._lock = asyncio.Lock()
        self._last_request = 0.0

    async def _get(self, path: str, params: dict | None = None) -> dict:
        # Serialize and pace calls even without an API key. Retry only transient failures.
        for attempt in range(3):
            async with self._lock:
                loop = asyncio.get_running_loop()
                await asyncio.sleep(max(0, self._last_request + 1.1 - loop.time()))
                self._last_request = loop.time()
                try:
                    response = await self.client.get(
                        "https://tonapi.io/v2/" + path,
                        params=params,
                        headers=self.headers,
                        timeout=15,
                        follow_redirects=False,
                    )
                except httpx.RequestError:
                    response = None
            if response is not None and response.status_code == 200:
                try:
                    data = response.json()
                    if not isinstance(data, dict):
                        raise ValueError
                    return data
                except ValueError:
                    raise ProviderError("TonAPI вернул некорректные данные.") from None
            status = response.status_code if response is not None else None
            if status in (401, 403):
                raise ProviderError("TonAPI отклонил доступ. Проверьте настройку TONAPI_TOKEN.")
            if status == 404:
                raise ProviderError("NFT или коллекция не найдены в TonAPI.")
            if status is not None and status != 429 and status < 500:
                raise ProviderError("TonAPI отклонил запрос. Проверьте адрес.")
            if attempt < 2:
                # Retry-After is bounded to prevent an unbounded handler wait.
                delay = 2**attempt
                if response is not None:
                    raw = response.headers.get("Retry-After", "")
                    if raw.isdigit():
                        delay = min(int(raw), 5)
                await asyncio.sleep(delay)
        raise ProviderError("TonAPI временно недоступен или ограничил запросы. Повторите позже.")

    async def nft(self, nft_address: str) -> dict:
        data = await self._get("nfts/" + address(nft_address))
        if not isinstance(data.get("address"), str):
            raise ProviderError("TonAPI вернул NFT без адреса.")
        return data

    async def scan(self, collection: str, maximum: int) -> Scan:
        collection = address(collection)
        if not 1 <= maximum <= 1000:
            raise ValueError("Лимит сканирования должен быть от 1 до 1000.")
        items, seen, offset = [], set(), 0
        while offset < maximum:
            limit = min(100, maximum - offset)
            data = await self._get(
                f"nfts/collections/{collection}/items", {"limit": limit, "offset": offset}
            )
            page = data.get("nft_items")
            if not isinstance(page, list) or any(
                not isinstance(item, dict) or not isinstance(item.get("address"), str)
                for item in page
            ):
                raise ProviderError("TonAPI вернул некорректный список NFT.")
            for item in page:
                if item["address"] not in seen:
                    seen.add(item["address"])
                    items.append(item)
            offset += len(page)
            if len(page) < limit:
                return Scan(items, offset, True)
        return Scan(items, offset, False)
