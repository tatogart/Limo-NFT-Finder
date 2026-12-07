import base64
import binascii
from decimal import Decimal

import pytest

from limo.config import Settings, address, collections
from limo.storage import Favorites
from limo.tonapi import cheapest, ton_price
from limo.views import nft_card

RAW = "0:" + "a" * 64


def item(value="1000000000", **extra):
    return {
        "address": RAW,
        "verified": True,
        "trust": "none",
        "index": 1,
        "metadata": {"name": "Gift #1", "attributes": [{"trait_type": "Model", "value": "Blue"}]},
        "sale": {"price": {"currency_type": "native", "decimals": 9, "value": value}},
        **extra,
    }


def test_prices_sort_exactly_and_filter_untrusted_and_other_currencies():
    expensive, cheap = item("1000000001"), item("1000000000")
    jetton = item(
        sale={
            "price": {"currency_type": "jetton", "decimals": 9, "value": "1", "token_name": "TON"}
        }
    )
    values = [expensive, item(verified=False), item(trust="blacklist"), jetton, cheap]
    assert cheapest(values, Decimal("1"), "blue") == [cheap]
    assert cheapest([expensive, cheap]) == [cheap, expensive]
    assert cheapest(values, query="missing") == []


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-1", "1.5", "９", "9" * 40, None])
def test_rejects_malformed_prices(value):
    assert ton_price(item(value)) is None


def test_public_label_is_escaped_and_not_claimed_as_telegram_identity():
    value = item(metadata={"name": "<b>fake</b>"}, owner={"address": RAW})
    value["sale"]["owner"] = {"address": "0:" + "b" * 64, "name": "<a>@fake</a>"}
    card = nft_card(value)
    assert "&lt;b&gt;fake&lt;/b&gt;" in card
    assert "Продавец (TonAPI)" in card
    assert "&lt;a&gt;@fake&lt;/a&gt;" in card
    assert "Telegram @username не установлен" in card


def test_addresses_are_validated_and_normalized():
    payload = bytes([0x11, 0]) + bytes.fromhex("a" * 64)
    friendly = base64.urlsafe_b64encode(
        payload + binascii.crc_hqx(payload, 0).to_bytes(2, "big")
    ).decode()
    assert address(friendly) == RAW
    assert address(RAW.upper().replace("0:", "00:")) == RAW
    with pytest.raises(ValueError):
        address("A" * 48)
    with pytest.raises(ValueError):
        address("../../secrets")
    assert collections(f"gift={friendly}") == {"gift": RAW}
    with pytest.raises(ValueError):
        collections(f"gift={RAW},gift={RAW}")


def test_secrets_are_hidden_in_settings_repr():
    settings = Settings("123:SECRET", "API_SECRET")
    assert "SECRET" not in repr(settings)


def test_favorites_are_private_and_can_be_removed(tmp_path):
    store = Favorites(str(tmp_path / "favorites.sqlite3"))
    assert store.add(1, RAW)
    assert store.add(1, RAW)
    assert store.list(1) == [RAW]
    assert store.list(2) == []
    store.remove(2, RAW)
    assert store.list(1) == [RAW]
    store.remove(1, RAW)
    assert store.list(1) == []


def test_favorites_quota_and_persistence(tmp_path):
    path = str(tmp_path / "favorites.sqlite3")
    store = Favorites(path)
    for i in range(100):
        assert store.add(1, f"0:{i:064x}")
    assert not store.add(1, RAW)
    assert store.add(1, "0:" + "0" * 64)
    assert len(Favorites(path).list(1)) == 100
    assert store.add(2, RAW)
