from html import escape

from limo.tonapi import ton_price


def safe(value: object, limit: int = 180) -> str:
    return escape(str(value)[:limit])


def nft_card(item: dict) -> str:
    metadata = item.get("metadata") or {}
    sale = item.get("sale") or {}
    # A listed NFT's current on-chain owner can be a sale contract.
    owner = sale.get("owner") or item.get("owner") or {}
    label = "Продавец (TonAPI)" if sale.get("owner") else "Владелец в блокчейне"
    price = ton_price(item)
    price_text = f"{price:f} TON" if price is not None else "нет цены в TON"
    lines = [
        f"<b>{safe(metadata.get('name', 'NFT без названия'))}</b>",
        f"Адрес: <code>{safe(item['address'], 100)}</code>",
        f"Цена по TonAPI: {price_text}",
        f"{label}: <code>{safe(owner.get('address', 'не указан'), 100)}</code>",
    ]
    if owner.get("name"):
        lines.append(f"Публичная метка TonAPI: {safe(owner['name'])}")
    if sale and not sale.get("owner"):
        lines.append("Владелец может быть контрактом продажи; продавец не указан.")
    lines.append("Telegram @username не установлен; метка не подтверждает аккаунт Telegram.")
    if not item.get("verified"):
        lines.append("Принадлежность к коллекции не подтверждена TonAPI.")
    if item.get("trust") == "blacklist" or owner.get("is_scam"):
        lines.append("⚠️ TonAPI пометил NFT или адрес как подозрительный.")
    return "\n".join(lines)
