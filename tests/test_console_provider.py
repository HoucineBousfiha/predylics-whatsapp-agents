import asyncio

import pytest

from app.config import BASE_DIR
from app.whatsapp.base import WhatsAppError
from app.whatsapp.console import ConsoleProvider


def test_reads_local_media_inside_the_project():
    provider = ConsoleProvider(media_root=BASE_DIR)
    content, mime = asyncio.run(provider.download_media("local:samples/bilan-P01.pdf"))
    assert content.startswith(b"%PDF") and mime == "application/pdf"


@pytest.mark.parametrize("media_id", ["local:../../etc/passwd", "local:nope.pdf", "META123"])
def test_refuses_media_outside_project_or_missing(media_id):
    with pytest.raises(WhatsAppError):
        asyncio.run(ConsoleProvider(media_root=BASE_DIR).download_media(media_id))


def test_drain_filters_by_recipient():
    provider = ConsoleProvider(media_root=BASE_DIR)
    asyncio.run(provider.send_text("B", "111", "a"))
    asyncio.run(provider.send_text("B", "222", "b"))
    assert [m.body for m in provider.drain("222")] == ["b"]
    assert [m.body for m in provider.drain()] == ["a"]
