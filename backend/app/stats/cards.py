"""Per-card stats: win rate in the games where a card was drawn, and where it was cast.

"Drawn" means the card reached its owner's hand from the library: it was in the kept opening hand,
or was drawn or tutored to hand later. Basic lands and commanders are left out. A card counts once per
game however many times it was drawn. A nonbasic land counts as "cast" in the games its owner played it
from hand (or another zone) as a land drop; one fetched straight onto the battlefield is neither.

Read these with care:
- Small samples: a card drawn in 12 games has a 95% interval about 50 points wide. Rows drawn in
  fewer than ``MIN_GAMES`` games are flagged ``low_sample`` and the CLI hides them.
- Game length: the longer a game runs, the more cards get drawn, so a deck that wins long games
  makes its whole library look a little better. ``rate_not_drawn`` and ``delta`` (drawn minus not
  drawn) help separate the card from the game length.
- Card impact is the same idea for cards *cast*: win rate in the games the deck cast it, minus the
  deck's overall win rate. Each card gets a verdict from its 95% interval (``helps`` when the whole
  interval is above 0, ``hurts`` when below, else ``unclear``) and a reliability badge from how many
  games it was cast in (``solid`` 100+, ``some`` 30+, ``little`` fewer).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from app.decks.validate import is_basic_land
from app.stats.core import Rate, wilson
from app.stats.model import GameSummary

MIN_GAMES = 30
IMPACT_MIN_CAST = 5  # cards cast in fewer games are left out of card impact altogether
SOLID_GAMES = 100


@dataclass
class CardUsage:
    """Cards each seat drew and cast in one game (names, basic lands and commanders already removed)."""

    drawn: dict[int, set[str]] = field(default_factory=dict)
    cast: dict[int, set[str]] = field(default_factory=dict)


def _countable(card: dict[str, Any]) -> bool:
    name = card.get("card")
    return bool(name) and not card.get("commander") and not is_basic_land(str(name))


def card_usage(events: Iterable[dict[str, Any]], commanders: Sequence[Sequence[str]] = ()) -> CardUsage:
    """Read one game's events. ``commanders`` (per seat) also excludes commanders by name."""
    # Forge names a two-faced commander by its front face; the deck has "Front // Back"
    excluded = [set(c) | {n.split(" // ")[0] for n in c} for c in commanders]
    usage = CardUsage()
    hands: dict[int, dict[int, str]] = {}  # before play starts: seat -> card id -> name
    in_hand_as: dict[Any, tuple[str, bool]] = {}  # card id -> name and "is a land" when last drawn
    playing = False

    def skip(seat: int, name: str) -> bool:
        return seat < len(excluded) and name in excluded[seat]

    for ev in events:
        kind = ev.get("type")
        if kind == "turn_start" and not playing:
            # the kept opening hands (mulligans and London bottoms are already resolved)
            playing = True
            for seat, cards in hands.items():
                usage.drawn.setdefault(seat, set()).update(n for n in cards.values() if not skip(seat, n))
        elif kind in ("draw", "zone_change"):
            card = ev.get("card", {})
            owner = card.get("owner")
            if owner is None or not _countable(card):
                continue
            seat, name, cid = int(owner), str(card["card"]), card.get("id")
            to_hand = ev.get("from") == "Library" and ev.get("to") == "Hand"
            if to_hand:
                in_hand_as[cid] = (name, bool(card.get("land")))
            if not playing:
                if to_hand:
                    hands.setdefault(seat, {})[cid] = name
                elif ev.get("from") == "Hand":
                    hands.get(seat, {}).pop(cid, None)
            elif to_hand and not skip(seat, name):
                usage.drawn.setdefault(seat, set()).add(name)
        elif kind == "spell_cast":
            src = ev.get("source", {})
            owner = src.get("owner")
            # a card counts as cast for its own deck only when its owner cast it, not an opponent
            # casting it from exile (Tinybones) or a copy they took. Older logs have no caster seat.
            caster = ev.get("seat", owner)
            if (
                owner is not None
                and caster == owner
                and _countable(src)
                and not skip(int(owner), str(src["card"]))
            ):
                usage.cast.setdefault(int(owner), set()).add(str(src["card"]))
        elif kind == "land_played":
            card = ev.get("card", {})
            owner = card.get("owner")
            if owner is None or ev.get("seat", owner) != owner or not _countable(card):
                continue
            # A two-faced card played as its back face is logged by that face: count it under the name it
            # was drawn by, and not at all when that is a spell (Boggart Trawler played as Boggart Bog)
            name, land = in_hand_as.get(card.get("id"), (str(card["card"]), True))
            if land and not skip(int(owner), name):
                usage.cast.setdefault(int(owner), set()).add(name)
    return usage


@dataclass(frozen=True)
class CardRow:
    card: str
    games_drawn: int
    wins_when_drawn: int
    rate_drawn: Rate
    rate_not_drawn: Rate
    delta: float  # drawn minus not drawn
    games_cast: int
    rate_cast: Rate
    low_sample: bool


def card_win_rates(
    games: Sequence[tuple[GameSummary, CardUsage]], slots: int, min_games: int = MIN_GAMES
) -> list[list[CardRow]]:
    """For each deck slot, one row per card it drew in at least one game, most-drawn first."""
    out: list[list[CardRow]] = []
    for slot in range(slots):
        played = [(g, u) for g, u in games if slot in g.seat_order]
        n = len(played)
        drawn_in: dict[str, list[bool]] = {}
        cast_in: dict[str, list[bool]] = {}
        for g, u in played:
            seat = g.seat_order.index(slot)
            won = g.winner_slot == slot
            for name in u.drawn.get(seat, ()):
                drawn_in.setdefault(name, []).append(won)
            for name in u.cast.get(seat, ()):
                cast_in.setdefault(name, []).append(won)
        total_wins = sum(1 for g, _ in played if g.winner_slot == slot)
        rows = []
        for name, wins in drawn_in.items():
            k, d = sum(wins), len(wins)
            drawn = wilson(k, d)
            not_drawn = wilson(total_wins - k, n - d)
            casts = cast_in.get(name, [])
            rows.append(
                CardRow(
                    card=name,
                    games_drawn=d,
                    wins_when_drawn=k,
                    rate_drawn=drawn,
                    rate_not_drawn=not_drawn,
                    delta=drawn.rate - not_drawn.rate if n - d else 0.0,
                    games_cast=len(casts),
                    rate_cast=wilson(sum(casts), len(casts)),
                    low_sample=d < min_games,
                )
            )
        rows.sort(key=lambda r: (-r.games_drawn, r.card))
        out.append(rows)
    return out


def card_impact(
    rows: Sequence[CardRow], deck_rate: float, min_games: int = IMPACT_MIN_CAST
) -> list[dict[str, Any]]:
    """Card impact: win rate when cast minus the deck's win rate, with a verdict and a reliability badge,
    for cards cast in at least ``min_games`` games, biggest impact first."""
    out = []
    for r in rows:
        if r.games_cast < min_games:
            continue
        # rounded so float noise (a 0 win rate's interval starting at 1e-17) can't make a verdict
        low, high = round(r.rate_cast.low - deck_rate, 6), round(r.rate_cast.high - deck_rate, 6)
        out.append(
            {
                "card": r.card,
                "games_cast": r.games_cast,
                "impact": r.rate_cast.rate - deck_rate,
                "low": low,
                "high": high,
                "verdict": "helps" if low > 0 else "hurts" if high < 0 else "unclear",
                "reliability": "solid"
                if r.games_cast >= SOLID_GAMES
                else "some"
                if r.games_cast >= MIN_GAMES
                else "little",
            }
        )
    return sorted(out, key=lambda x: -float(x["impact"]))
