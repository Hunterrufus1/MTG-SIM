"""Card data for the app: downloaded from Scryfall on first launch, and again from the Settings page.

Runs in a background thread; the web app shows its progress from ``status()``.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.engine import Engine

from app.models import Card, CardAlias
from app.models.base import utcnow

log = logging.getLogger("mtgsim.cards")


def card_counts(engine: Engine) -> tuple[int, int]:
    with engine.connect() as c:
        cards = c.scalar(select(func.count()).select_from(Card)) or 0
        aliases = c.scalar(select(func.count()).select_from(CardAlias)) or 0
    return int(cards), int(aliases)


class CardSync:
    """Downloads the Scryfall bulk files into ``folder`` and loads them into the database, one at a time."""

    STEPS = {
        "cards": "Downloading the card list from Scryfall",
        "loading": "Saving the card list",
        "aliases": "Downloading renamed printings (Secret Lair and others)",
        "loading_aliases": "Saving renamed printings",
    }

    def __init__(
        self,
        engine: Engine,
        folder: Path,
        on_done: Callable[[], None] | None = None,
        download: Callable[..., Path] | None = None,
    ) -> None:
        self.engine = engine
        self.folder = folder
        self.on_done = on_done
        self._download = download
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self.step: str | None = None
        self.error: str | None = None
        self.finished_at: str | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> bool:
        """Start a sync unless one is running. Returns whether it started."""
        with self._lock:
            if self.running:
                return False
            self.error = None
            self.step = "cards"
            self._thread = threading.Thread(target=self._run, name="mtgsim card sync", daemon=True)
            self._thread.start()
            return True

    def wait(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def status(self) -> dict[str, Any]:
        cards, aliases = card_counts(self.engine)
        return {
            "cards": cards,
            "aliases": aliases,
            "syncing": self.running,
            "step": self.STEPS.get(self.step or "") if self.running else None,
            "error": self.error,
            "finished_at": self.finished_at,
        }

    def _run(self) -> None:
        from app.cards.scryfall import download_oracle_cards, sync_aliases, sync_cards

        download = self._download or download_oracle_cards
        self.folder.mkdir(parents=True, exist_ok=True)
        oracle = self.folder / "oracle-cards.json"
        artwork = self.folder / "unique-artwork.json"
        try:
            self.step = "cards"
            download(oracle)
            self.step = "loading"
            n = sync_cards(self.engine, oracle)
            log.info("synced %s cards", n)
            oracle.unlink(missing_ok=True)
            if self.on_done:
                self.on_done()  # decks can be checked from here on
            try:
                self.step = "aliases"
                download(artwork, kind="unique_artwork")
                self.step = "loading_aliases"
                a = sync_aliases(self.engine, artwork)
                log.info("synced %s renamed-printing names", a)
            except Exception as e:  # the cards themselves are in; only renamed printings won't resolve
                log.exception("renamed printings sync failed")
                self.error = f"Renamed printings (Secret Lair names) couldn't be downloaded ({e})."
            finally:
                artwork.unlink(missing_ok=True)
            self.finished_at = utcnow().isoformat()
        except Exception as e:
            log.exception("card sync failed")
            self.error = f"The card list couldn't be downloaded from Scryfall ({e})."
        finally:
            self.step = None
            if self.on_done:
                self.on_done()
