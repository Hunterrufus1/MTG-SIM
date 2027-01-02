"""Deck types Forge's AI plays by (its DeckPlan archetypes), which a deck's owner can force in its hints."""

from __future__ import annotations

from typing import Literal, get_args

Archetype = Literal["aggro", "burn", "control", "combo", "ramp", "lands", "midrange"]
ARCHETYPES: tuple[str, ...] = get_args(Archetype)

# Themes (at most two per deck). Forge's commander plan knows all but storm, discard, lifegain, blink and
# donate; the bridge also raises the play priority of cards whose rules text fits a theme (engine-bridge
# DeckHints).
Theme = Literal[
    "tokens",
    "counters",
    "reanimator",
    "storm",
    "voltron",
    "aristocrats",
    "spellslinger",
    "landfall",
    "artifacts",
    "tribal",
    "stax",
    "discard",
    "lifegain",
    "blink",
    "donate",
]
THEMES: tuple[str, ...] = get_args(Theme)
MAX_THEMES = 2

# Tags on single cards: cast it early (a land is played before the other lands, Forge patch 0040), key card
# of the deck, don't discard it, sacrifice it first, blink it
# first (the deck's blink spells pick it before anything else), don't blink it (never blinked by choice) and
# tutor for it (the deck's tutors, fetch lands and other library searches take it first, Forge patch 0039),
# give it away (the first thing the deck hands to an opponent, Forge patch 0044) and never give it away.
Tag = Literal[
    "cast_early", "key", "keep", "sacrifice_first", "blink", "no_blink", "tutor", "donate", "no_donate"
]
TAGS: tuple[str, ...] = get_args(Tag)
# tags a card can't have together, with the words the page uses
OPPOSITE_TAGS: tuple[tuple[Tag, Tag, str], ...] = (
    ("blink", "no_blink", "blink and don't blink"),
    ("donate", "no_donate", "give away and never give away"),
)

# Combos: two or more cards of the deck that win together. The AI puts one together once its other cards
# are in play or in hand, tutors fetch the last missing card (Forge patch 0033), and once it is on the table
# the AI repeats its loop while each round gains something (patch 0034). Forge's combo code takes a combo of
# any size; MAX_COMBO_CARDS is only a sanity cap on what the page sends.
MAX_COMBOS = 20
MIN_COMBO_CARDS = 2
MAX_COMBO_CARDS = 10
