"""A failed download is told by its HTTP status. The address stays out of the text: it may hold what only ThinkOS and the
channel should know.

    python -m pytest tests/python/test_download_errors.py
"""
import asyncio
import re
import sys
from pathlib import Path

import httpx
import pytest

SERVER = Path(__file__).resolve().parents[2] / "server"
sys.path.insert(0, str(SERVER))

import http_status  # noqa: E402
import telegram_bot  # noqa: E402

TOKEN = "123456789:" + "A" * 35


def _answer(status: int) -> httpx.Response:
    return httpx.Response(status, request=httpx.Request("GET", f"https://files.example/bot{TOKEN}/a.jpg?access_token=x"))


def test_a_good_answer_passes():
    http_status.check(_answer(200))


@pytest.mark.parametrize("status", [302, 403, 404, 500])
def test_any_other_status_is_told_without_the_address(status):
    with pytest.raises(http_status.BadStatus) as caught:
        http_status.check(_answer(status))
    assert str(caught.value).startswith(f"HTTP {status}")
    assert "files.example" not in str(caught.value) and "access_token" not in str(caught.value)


def test_a_telegram_file_that_cannot_be_fetched(tmp_path):
    def provider(request: httpx.Request) -> httpx.Response:
        if "getFile" in request.url.path:
            return httpx.Response(200, json={"ok": True, "result": {"file_path": "photos/a.jpg"}})
        return httpx.Response(404)

    async def go():
        bot = telegram_bot.TelegramBot.__new__(telegram_bot.TelegramBot)
        bot.token, bot.download_dir = TOKEN, str(tmp_path)
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as client:
            photo = {"message_id": 1, "chat": {"id": 5}, "photo": [{"file_id": "f", "file_size": 10}]}
            return await bot._ingest_attachment(client, photo), (await bot._tai_ve_ram(client, "f"))[1]

    for text in asyncio.run(go()):
        assert "HTTP 404" in text
        assert TOKEN not in text and "api.telegram.org" not in text


def test_channels_do_not_word_errors_with_the_address():
    found = [path.name for path in sorted([*SERVER.glob("*_bot.py"), *SERVER.glob("channels/*.py")])
             if re.search(r"\.raise_for_status\(", path.read_text("utf-8"))]
    assert found == []


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
