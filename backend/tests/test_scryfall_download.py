"""The oracle-cards download, against fake Scryfall responses (the sandbox can't reach Scryfall)."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.cards.scryfall import BULK_INDEX, ORACLE_CARDS, ScryfallError, download_oracle_cards

FILE = "https://data.scryfall.io/oracle-cards/oracle-cards-20261124.json"
JSONL = "https://data.scryfall.io/oracle-cards/oracle-cards-20261124.jsonl.gz"
BODY = b'[{"object": "card", "name": "Sol Ring"}]'


def client(routes: dict[str, Callable[[], httpx.Response]], seen: list[str]) -> httpx.Client:
    def handle(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        seen.append(url)
        if url in routes:
            return routes[url]()
        return httpx.Response(404, json={"object": "error", "status": 404})

    return httpx.Client(transport=httpx.MockTransport(handle))


def entry(**extra: Any) -> dict[str, Any]:
    return {"object": "bulk_data", "type": "oracle_cards", "uri": f"{BULK_INDEX}/abc", **extra}


def file_response() -> httpx.Response:
    return httpx.Response(200, content=BODY)


def test_direct_oracle_cards_object(tmp_path: Path) -> None:
    seen: list[str] = []
    routes = {ORACLE_CARDS: lambda: httpx.Response(200, json=entry(download_uri=FILE)), FILE: file_response}
    out = download_oracle_cards(tmp_path / "o.json", client(routes, seen))
    assert out.read_bytes() == BODY
    assert seen == [ORACLE_CARDS, FILE]
    assert not (tmp_path / "o.json.part").exists()


def test_falls_back_to_the_list_when_the_direct_object_has_no_link(tmp_path: Path) -> None:
    seen: list[str] = []
    listing = {"object": "list", "data": [{"type": "default_cards"}, entry(download_uri=FILE)]}
    routes = {
        ORACLE_CARDS: lambda: httpx.Response(200, json=entry()),
        BULK_INDEX: lambda: httpx.Response(200, json=listing),
        FILE: file_response,
    }
    assert download_oracle_cards(tmp_path / "o.json", client(routes, seen)).read_bytes() == BODY


def test_list_entry_without_download_uri_follows_its_uri(tmp_path: Path) -> None:
    """The failure seen against live Scryfall: the list entry had no ``download_uri``."""
    seen: list[str] = []
    routes = {
        BULK_INDEX: lambda: httpx.Response(200, json={"object": "list", "data": [entry()]}),
        f"{BULK_INDEX}/abc": lambda: httpx.Response(200, json=entry(download_uri=FILE)),
        FILE: file_response,
    }
    assert download_oracle_cards(tmp_path / "o.json", client(routes, seen)).read_bytes() == BODY
    assert seen == [ORACLE_CARDS, BULK_INDEX, f"{BULK_INDEX}/abc", FILE]


def test_clear_error_when_no_link_anywhere(tmp_path: Path) -> None:
    routes = {
        ORACLE_CARDS: lambda: httpx.Response(429, json={"object": "error", "details": "slow down"}),
        BULK_INDEX: lambda: httpx.Response(200, json={"object": "list", "data": [entry(uri=None)]}),
    }
    with pytest.raises(ScryfallError, match="no download link.*HTTP 429"):
        download_oracle_cards(tmp_path / "o.json", client(routes, []))
    assert not (tmp_path / "o.json").exists()


def test_failed_file_download_keeps_the_old_copy(tmp_path: Path) -> None:
    dest = tmp_path / "o.json"
    dest.write_bytes(b"old")
    routes = {
        ORACLE_CARDS: lambda: httpx.Response(200, json=entry(download_uri=FILE)),
        FILE: lambda: httpx.Response(503),
    }
    with pytest.raises(ScryfallError, match="HTTP 503"):
        download_oracle_cards(dest, client(routes, []))
    assert dest.read_bytes() == b"old"


def test_jsonl_download_uri_seen_live(tmp_path: Path) -> None:
    """Scryfall's live oracle_cards object on 2026-11-24 had only ``jsonl_download_uri``."""
    live = {
        "object": "bulk_data",
        "id": "27bf3214-1271-490b-bdfe-c0be6c23d02e",
        "type": "oracle_cards",
        "uri": f"{BULK_INDEX}/27bf3214",
        "name": "Oracle Cards",
        "description": "One Scryfall card object for each Oracle ID.",
        "updated_at": "2026-11-24T10:00:00.000+00:00",
        "compressed_size": 30000000,
        "jsonl_download_uri": JSONL,
    }
    seen: list[str] = []
    routes = {ORACLE_CARDS: lambda: httpx.Response(200, json=live), JSONL: file_response}
    assert download_oracle_cards(tmp_path / "o.json", client(routes, seen)).read_bytes() == BODY
    assert seen == [ORACLE_CARDS, JSONL]
