from unittest.mock import AsyncMock

import httpx
import pytest

from limo.tonapi import ProviderError, TonAPI

RAW = "0:" + "a" * 64


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setattr("limo.tonapi.asyncio.sleep", AsyncMock())


async def test_paginated_scan_is_bounded_and_deduplicated():
    offsets = []

    def handler(request):
        assert request.headers["Authorization"] == "Bearer test-key"
        assert request.url.path == f"/v2/nfts/collections/{RAW}/items"
        offset, limit = int(request.url.params["offset"]), int(request.url.params["limit"])
        offsets.append((offset, limit))
        return httpx.Response(
            200,
            json={"nft_items": [{"address": f"0:{i:064x}"} for i in range(offset, offset + limit)]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await TonAPI(client, "test-key").scan(RAW, 125)
    assert offsets == [(0, 100), (100, 25)]
    assert result.scanned == 125
    assert len(result.items) == 125
    assert not result.complete


async def test_empty_collection_is_complete():
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"nft_items": []}))
    ) as client:
        result = await TonAPI(client).scan(RAW, 200)
    assert result.complete and result.scanned == 0


async def test_rate_limit_retries_then_succeeds():
    attempts = []

    def handler(request):
        attempts.append(request)
        if len(attempts) < 3:
            return httpx.Response(429, headers={"Retry-After": "999999"})
        return httpx.Response(200, json={"address": RAW})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        assert (await TonAPI(client).nft(RAW))["address"] == RAW
    assert len(attempts) == 3


@pytest.mark.parametrize("status", [401, 403, 404, 429, 500])
async def test_errors_do_not_echo_secret_bodies_or_urls(status):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(status, text="test-key secret response")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ProviderError) as exc:
            await TonAPI(client, "test-key").nft(RAW)
    assert "test-key" not in str(exc.value)
    assert "secret response" not in str(exc.value)
    assert len(requests) == (3 if status in (429, 500) else 1)


async def test_malformed_success_response_fails_explicitly():
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"nft_items": "wrong"}))
    ) as client:
        with pytest.raises(ProviderError):
            await TonAPI(client).scan(RAW, 100)
