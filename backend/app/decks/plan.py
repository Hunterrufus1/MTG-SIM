"""Deck types Forge's AI plays by (its DeckPlan archetypes), which a deck's owner can force in its hints."""

from __future__ import annotations

from typing import Literal, get_args

Archetype = Literal["aggro", "burn", "control", "combo", "ramp", "lands", "midrange"]
ARCHETYPES: tuple[str, ...] = get_args(Archetype)
