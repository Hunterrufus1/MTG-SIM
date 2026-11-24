"""Rules presets. A preset fills every setting; the user can change any of them."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from typing import Any, Literal

Format = Literal["4p", "1v1"]


@dataclass(frozen=True)
class Rules:
    preset: str
    starting_life: int
    commander_damage: int  # 0 = off
    banned_list: str  # official | duel | none
    first_mulligan_free: bool
    turn_cap: int  # rounds; 0 = none. Draw when the starting player's turn_cap-th turn begins.
    color_identity_check: bool = True
    mulligan: str = "london"

    def to_bridge(self) -> dict[str, Any]:
        """The part of the rules the engine enforces."""
        return {
            "starting_life": self.starting_life,
            "commander_damage": self.commander_damage,
            "first_mulligan_free": self.first_mulligan_free,
            "turn_cap": self.turn_cap,
        }

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


def preset(name: str, fmt: Format) -> Rules:
    four = fmt == "4p"
    if name == "standard":
        return Rules("standard", 40, 21, "official", four, 25)
    if name == "duel":
        return Rules("duel", 20, 21, "duel", False, 25)
    raise ValueError(f"unknown preset {name!r} (standard, duel)")


def custom(base: Rules, **changes: Any) -> Rules:
    allowed = {
        "starting_life",
        "commander_damage",
        "banned_list",
        "first_mulligan_free",
        "turn_cap",
        "color_identity_check",
    }
    bad = set(changes) - allowed
    if bad:
        raise ValueError(f"unknown rules settings: {sorted(bad)}")
    r = replace(base, preset="custom", **changes)
    if r.starting_life < 1:
        raise ValueError("starting_life must be at least 1")
    if r.commander_damage < 0:
        raise ValueError("commander_damage must be 0 (off) or more")
    if r.turn_cap < 0 or r.turn_cap == 1:
        raise ValueError("turn_cap must be 0 (none) or at least 2")
    if r.banned_list not in ("official", "duel", "none"):
        raise ValueError("banned_list must be official, duel or none")
    return r
