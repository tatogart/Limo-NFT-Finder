import asyncio
import shlex
from decimal import Decimal, InvalidOperation

from aiogram import Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import Message

from limo.config import Settings, address
from limo.storage import Favorites
from limo.tonapi import ProviderError, TonAPI, cheapest
from limo.views import nft_card, safe

HELP = """<b>Limo NFT Finder</b>
/collections — настроенные коллекции
/nft адрес — NFT и публичный владелец
/owner адрес — публичный владелец NFT
/search коллекция [текст] — поиск в части коллекции
/low коллекция [максимум_TON|*] [текст] — предложения по возрастанию цены
/gifts коллекция [максимум_TON|*] [текст] — то же для настроенных подарков в TON
/save адрес — сохранить NFT
/favorites — избранное
/remove адрес — удалить из избранного
/sources — статус источников

Коллекция — alias из /collections или адрес TON (кроме /gifts).
Текст ищется по названию, номеру и атрибутам; регистр не важен.
Пример: /low my_collection 10 Blue
Результаты ограничены просмотренной частью коллекции. Цены могут измениться.
Связь кошелька с Telegram @username не определяется."""

SOURCES = """<b>Источники v0.1</b>
TonAPI: реализован адаптер чтения NFT, коллекций, владельца и sale.price.
Публичные метки TonAPI не подтверждают Telegram @username.
Подарки: только NFT в TON из коллекций GIFT_COLLECTIONS, заданных оператором.
Getgems, Portals, MRKT, Tonnel, Fragment, TON Center: отдельных интеграций нет.
Скрытые аккаунты, подарки вне блокчейна и глобальный поиск не поддерживаются.
Живую работу с API нужно проверить в окружении с действующими токенами."""


def build_router(settings: Settings, api: TonAPI, favorites: Favorites) -> Router:
    router = Router()
    active: set[int] = set()

    @router.message(CommandStart())
    @router.message(Command("help"))
    async def help_message(message: Message):
        await message.answer(HELP)

    @router.message(Command("sources"))
    async def sources(message: Message):
        await message.answer(SOURCES)

    @router.message(Command("collections"))
    async def collection_list(message: Message):
        lines = ["<b>Настроенные коллекции</b>"]
        for label, mapping in [
            ("NFT", settings.nft_collections),
            ("Подарки в TON", settings.gift_collections),
        ]:
            lines.append(label + ":")
            lines.extend(f"{safe(k)}: <code>{safe(v)}</code>" for k, v in mapping.items())
            if not mapping:
                lines.append("Пока не настроены оператором.")
        # Send separately to keep arbitrary operator configuration below Telegram limits.
        for line in lines:
            await message.answer(line)

    @router.message(Command("favorites"))
    async def favorite_list(message: Message):
        if not message.from_user:
            return
        values = await asyncio.to_thread(favorites.list, message.from_user.id)
        if not values:
            await message.answer("Избранное пусто. Добавьте NFT: /save адрес")
        for start in range(0, len(values), 20):
            await message.answer(
                "\n".join(f"<code>{safe(v)}</code>" for v in values[start : start + 20])
            )

    @router.message(Command("save", "remove"))
    async def favorite_change(message: Message, command: CommandObject):
        if not message.from_user:
            return
        try:
            value = address(command.args or "")
        except ValueError as exc:
            await message.answer(str(exc))
            return
        if command.command.lower() == "save":
            added = await asyncio.to_thread(favorites.add, message.from_user.id, value)
            await message.answer("Адрес сохранён." if added else "Лимит избранного: 100 адресов.")
        else:
            await asyncio.to_thread(favorites.remove, message.from_user.id, value)
            await message.answer("Адрес удалён из избранного.")

    @router.message(Command("nft", "owner", "search", "low", "gifts"))
    async def lookup(message: Message, command: CommandObject):
        if not message.from_user:
            return
        user_id = message.from_user.id
        if user_id in active:
            await message.answer("Предыдущий поиск ещё выполняется.")
            return
        active.add(user_id)
        try:
            args = shlex.split(command.args or "")
            kind = command.command.lower()
            if kind in ("nft", "owner"):
                if len(args) != 1:
                    raise ValueError(f"Используйте /{kind} адрес_NFT")
                item = await api.nft(address(args[0]))
                await message.answer(nft_card(item))
                return
            if not args:
                raise ValueError(f"Используйте /{kind} коллекция; справка: /help")
            alias = args[0].lower()
            mapping = (
                settings.gift_collections
                if kind == "gifts"
                else {**settings.nft_collections, **settings.gift_collections}
            )
            if kind == "gifts" and alias not in mapping:
                raise ValueError("Выберите alias подарков из /collections. Их задаёт оператор.")
            collection = mapping.get(alias) or address(args[0])
            maximum = None
            if kind != "search" and len(args) > 1:
                if args[1] != "*":
                    try:
                        maximum = Decimal(args[1])
                    except InvalidOperation:
                        raise ValueError("Максимум — число TON или *. Пример: /low alias 10 Blue")
                    if not maximum.is_finite() or not 0 <= maximum <= Decimal("1e12"):
                        raise ValueError("Максимум TON должен быть от 0 до 1000000000000.")
                query = " ".join(args[2:])
            else:
                query = " ".join(args[1:])
            await message.answer("Читаю коллекцию через TonAPI…")
            scan = await asyncio.wait_for(api.scan(collection, settings.max_scan_items), timeout=90)
            if kind == "search":
                items = [item for item in scan.items if _matches(item, query)]
            else:
                items = cheapest(scan.items, maximum, query)
            scope = "конец коллекции достигнут" if scan.complete else "достигнут лимит просмотра"
            await message.answer(
                f"Просмотрено: {scan.scanned}; {scope}. Найдено: {len(items)}. "
                "Показываю до 5. Это снимок данных TonAPI, не глобальный минимум рынка."
            )
            for item in items[:5]:
                await message.answer(nft_card(item))
        except (ValueError, ProviderError) as exc:
            await message.answer(safe(exc, 500))
        except (TimeoutError, asyncio.TimeoutError):
            await message.answer("Поиск превысил время ожидания. Повторите позже.")
        except Exception:
            # Do not log exceptions that might contain Telegram or TonAPI credentials.
            await message.answer("Не удалось обработать данные. Повторите позже.")
        finally:
            active.discard(user_id)

    @router.message()
    async def fallback(message: Message):
        await message.answer("Выберите команду из /help")

    return router


def _matches(item: dict, query: str) -> bool:
    metadata = item.get("metadata") or {}
    text = f"{metadata.get('name', '')} {item.get('index', '')}"
    for attr in metadata.get("attributes") or []:
        if isinstance(attr, dict):
            text += f" {attr.get('trait_type', '')} {attr.get('value', '')}"
    return query.casefold() in text.casefold()
