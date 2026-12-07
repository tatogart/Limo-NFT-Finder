import asyncio
import logging

import httpx
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties

from limo.bot import build_router
from limo.config import Settings
from limo.storage import Favorites
from limo.tonapi import TonAPI


async def main() -> None:
    settings = Settings.from_env()
    favorites = Favorites(settings.database_path)
    async with httpx.AsyncClient() as client:
        api = TonAPI(client, settings.tonapi_token)
        dispatcher = Dispatcher()
        dispatcher.include_router(build_router(settings, api, favorites))
        async with Bot(
            settings.bot_token,
            default=DefaultBotProperties(parse_mode="HTML", link_preview_is_disabled=True),
        ) as bot:
            await dispatcher.start_polling(
                bot,
                allowed_updates=["message"],
                tasks_concurrency_limit=8,
            )


def run() -> None:
    # Library debug/error logs can contain credential-bearing request URLs.
    logging.disable(logging.CRITICAL)
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
    except Exception:
        raise SystemExit(
            "Бот не запущен или остановлен. Проверьте BOT_TOKEN, настройки и доступ к сети. "
            "Подробности запросов скрыты для защиты токенов."
        ) from None


if __name__ == "__main__":
    run()
