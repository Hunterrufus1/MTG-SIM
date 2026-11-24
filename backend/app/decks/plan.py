"""Deck types Forge's AI plays by (its DeckPlan archetypes), which a deck's owner can force in its hints."""

from __future__ import annotations

from typing import Literal, get_args

Archetype = Literal["aggro", "burn", "control", "combo", "ramp", "lands", "midrange"]
ARCHETYPES: tuple[str, ...] = get_args(Archetype)

# Themes (at most two per deck). Forge's commander plan knows all but storm, discard and lifegain; the bridge
# also raises the play priority of cards whose rules text fits a theme (engine-bridge DeckHints).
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
]
THEMES: tuple[str, ...] = get_args(Theme)
MAX_THEMES = 2

# Tags on single cards: cast it early, key card of the deck, don't discard it, sacrifice it first.
Tag = Literal["cast_early", "key", "keep", "sacrifice_first"]
TAGS: tuple[str, ...] = get_args(Tag)
