"""Import decks from Moxfield and Archidekt links.

Both sites have unofficial JSON endpoints (not documented APIs), so the shapes handled here come from
their current responses and may change. Moxfield also rate-limits and sometimes blocks server
requests; when an import fails the user can paste the list instead (``POST /decks/parse``).
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from app.decks.parser import DeckLine, ParsedDeck

USER_AGENT = "mtg-sim deck importer"
_MOXFIELD = re.compile(r"^https?://(?:www\.)?moxfield\.com/decks/(?P<id>[A-Za-z0-9_-]+)")
_ARCHIDEKT = re.compile(r"^https?://(?:www\.)?archidekt\.com/(?:api/)?decks/(?P<id>\d+)")


class ImportError_(ValueError):
    """The link isn't a supported deck, or the site didn't return one."""


def source_of(url: str) -> tuple[str, str] | None:
    """('moxfield' | 'archidekt', deck id) for a supported link, else None."""
    url = url.strip()
    if m := _MOXFIELD.match(url):
        return "moxfield", m["id"]
    if m := _ARCHIDEKT.match(url):
        return "archidekt", m["id"]
    return None


def fetch_deck(url: str, client: httpx.Client | None = None) -> ParsedDeck:
    src = source_of(url)
    if src is None:
        raise ImportError_("only moxfield.com/decks/... and archidekt.com/decks/... links can be imported")
    site, deck_id = src
    api = (
        f"https://api2.moxfield.com/v3/decks/all/{deck_id}"
        if site == "moxfield"
        else f"https://archidekt.com/api/decks/{deck_id}/"
    )
    own = client is None
    c = client or httpx.Client(timeout=20, headers={"User-Agent": USER_AGENT}, follow_redirects=True)
    try:
        resp = c.get(api)
    except httpx.HTTPError as e:
        raise ImportError_(f"couldn't reach {site}: {e}") from e
    finally:
        if own:
            c.close()
    if resp.status_code == 404:
        raise ImportError_(f"{site} says that deck doesn't exist or is private")
    if resp.status_code != 200:
        raise ImportError_(f"{site} answered {resp.status_code}; try pasting the list instead")
    data = resp.json()
    return from_moxfield(data) if site == "moxfield" else from_archidekt(data)


def from_moxfield(data: dict[str, Any]) -> ParsedDeck:
    deck = ParsedDeck(name=str(data.get("name") or "Moxfield deck"))
    boards = data.get("boards") or {}

    def entries(board: str) -> list[dict[str, Any]]:
        b = boards.get(board) or {}
        cards = b.get("cards") or {}
        return list(cards.values()) if isinstance(cards, dict) else list(cards)

    for e in entries("commanders"):
        deck.commanders.append(str(e["card"]["name"]))
    # A companion sits outside the 100; signature spells (Oathbreaker) aren't Commander.
    for line, e in enumerate(entries("mainboard"), start=1):
        deck.cards.append(DeckLine(str(e["card"]["name"]), int(e.get("quantity", 1)), line))
    if not deck.commanders:
        deck.errors.append("the Moxfield deck has no commander")
    return deck


def from_archidekt(data: dict[str, Any]) -> ParsedDeck:
    deck = ParsedDeck(name=str(data.get("name") or "Archidekt deck"))
    # categories can be left out of the deck (Maybeboard, Sideboard and user-made ones)
    excluded = {str(c["name"]) for c in data.get("categories") or [] if c.get("includedInDeck") is False} | {
        "Maybeboard",
        "Sideboard",
    }
    line = 0
    for e in data.get("cards") or []:
        cats = [str(c) for c in e.get("categories") or []]
        card = e.get("card") or {}
        name = str((card.get("oracleCard") or {}).get("name") or card.get("name") or "")
        if not name:
            continue
        qty = int(e.get("quantity", 1))
        if "Commander" in cats:
            deck.commanders.extend([name] * qty)
        elif cats and cats[0] in excluded:
            continue
        else:
            line += 1
            deck.cards.append(DeckLine(name, qty, line))
    if not deck.commanders:
        deck.errors.append("the Archidekt deck has no card in the Commander category")
    return deck
