from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot, Dispatcher
from aiogram.types import Chat, Message, Update, User

from limo.bot import build_router
from limo.config import Settings
from limo.storage import Favorites
from limo.tonapi import Scan

RAW = "0:" + "a" * 64


@pytest.mark.parametrize(
    "text,called",
    [
        ("/low gifts NaN", False),
        ("/low gifts -1", False),
        ("/low gifts 2", True),
        ("/gifts missing", False),
        ("/search gifts Blue", True),
    ],
)
async def test_commands_validate_input_before_provider_call(tmp_path, monkeypatch, text, called):
    answer = AsyncMock()
    monkeypatch.setattr(Message, "answer", answer)
    api = AsyncMock()
    api.scan.return_value = Scan([], 0, True)
    settings = Settings("123456:TEST", nft_collections={"gifts": RAW})
    dp = Dispatcher()
    dp.include_router(build_router(settings, api, Favorites(str(tmp_path / "f.sqlite3"))))
    async with Bot(settings.bot_token) as bot:
        await dp.feed_update(
            bot,
            Update(
                update_id=1,
                message=Message(
                    message_id=1,
                    date=datetime.now(timezone.utc),
                    chat=Chat(id=1, type="private"),
                    from_user=User(id=1, is_bot=False, first_name="Test"),
                    text=text,
                ),
            ),
        )
    assert api.scan.called == called
    assert answer.called
