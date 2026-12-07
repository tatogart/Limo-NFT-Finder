import base64
import binascii
import os
import re
from dataclasses import dataclass, field

from dotenv import load_dotenv

ADDRESS = re.compile(r"(?:-?\d+:[0-9a-fA-F]{64}|[A-Za-z0-9_-]{48})\Z")


def address(value: str) -> str:
    value = value.strip()
    if not ADDRESS.fullmatch(value):
        raise ValueError("Нужен адрес TON: raw workchain:hex или 48 символов base64url.")
    if ":" in value:
        workchain, body = value.split(":")
        if not -128 <= int(workchain) <= 127:
            raise ValueError("Некорректный workchain TON.")
        return f"{int(workchain)}:{body.lower()}"
    decoded = base64.urlsafe_b64decode(value)
    if binascii.crc_hqx(decoded[:34], 0).to_bytes(2, "big") != decoded[34:]:
        raise ValueError("Некорректная контрольная сумма адреса TON.")
    if decoded[0] not in (0x11, 0x51):
        raise ValueError("Нужен адрес основной сети TON (mainnet).")
    workchain = int.from_bytes(decoded[1:2], "big", signed=True)
    return f"{workchain}:{decoded[2:34].hex()}"


def collections(value: str) -> dict[str, str]:
    result = {}
    for pair in filter(None, (part.strip() for part in value.split(","))):
        alias, sep, raw = pair.partition("=")
        alias = alias.strip().lower()
        if not sep or not re.fullmatch(r"[a-z0-9_-]{1,32}", alias) or alias in result:
            raise ValueError("Коллекции: уникальный alias=адрес, через запятую.")
        result[alias] = address(raw)
    return result


@dataclass(frozen=True)
class Settings:
    bot_token: str = field(repr=False)
    tonapi_token: str = field(default="", repr=False)
    nft_collections: dict[str, str] = field(default_factory=dict)
    gift_collections: dict[str, str] = field(default_factory=dict)
    database_path: str = "data/limo.sqlite3"
    max_scan_items: int = 200

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv(override=False)
        token = os.getenv("BOT_TOKEN", "").strip()
        if not token:
            raise ValueError("Задайте BOT_TOKEN в переменных окружения или локальном .env.")
        limit = int(os.getenv("MAX_SCAN_ITEMS", "200"))
        if not 1 <= limit <= 1000:
            raise ValueError("MAX_SCAN_ITEMS должен быть от 1 до 1000.")
        return cls(
            bot_token=token,
            tonapi_token=os.getenv("TONAPI_TOKEN", "").strip(),
            nft_collections=collections(os.getenv("NFT_COLLECTIONS", "")),
            gift_collections=collections(os.getenv("GIFT_COLLECTIONS", "")),
            database_path=os.getenv("DATABASE_PATH", "data/limo.sqlite3"),
            max_scan_items=limit,
        )
