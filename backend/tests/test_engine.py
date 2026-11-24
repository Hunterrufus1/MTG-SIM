"""Real games through the bridge. Needs MTGSIM_BRIDGE_JAR and MTGSIM_FORGE_ASSETS; skipped otherwise."""

import os
from pathlib import Path

import pytest

from app.engine.bridge import Bridge, BridgeConfig, BridgeError
from app.runs.rules import preset

pytestmark = pytest.mark.engine
NEEDS = pytest.mark.skipif(
    not (os.environ.get("MTGSIM_BRIDGE_JAR") and os.environ.get("MTGSIM_FORGE_ASSETS")),
    reason="engine not configured",
)
DECKS = Path(__file__).resolve().parents[2] / "data" / "decks"


def deck(name: str) -> dict:
    from app.decks.parser import parse_decklist

    return parse_decklist((DECKS / f"{name}.txt").read_text(), name=name).to_bridge()


@pytest.fixture(scope="module")
def bridge():  # type: ignore[no-untyped-def]
    with Bridge(BridgeConfig.from_env()) as b:
        yield b


@NEEDS
def test_same_seed_same_log(bridge: Bridge) -> None:
    req = {
        "game_id": "d",
        "decks": [deck("elves"), deck("wizards")],
        "seat_order": [0, 1],
        "rules": preset("standard", "1v1").to_bridge(),
        "seed": 1234,
    }
    a: list = []
    b: list = []
    ra = bridge.run_game(req, a.append)
    rb = bridge.run_game(req, b.append)
    assert a == b
    ra.pop("duration_ms")
    rb.pop("duration_ms")
    assert ra == rb


@NEEDS
def test_unknown_card_is_an_error(bridge: Bridge) -> None:
    bad = deck("elves")
    bad["cards"] = [*bad["cards"], {"name": "Not A Real Card", "qty": 1}]
    with pytest.raises(BridgeError, match="Not A Real Card"):
        bridge.run_game({"game_id": "x", "decks": [bad, deck("wizards")], "seat_order": [0, 1], "seed": 1})
    # the bridge is still usable afterwards
    r = bridge.run_game(
        {
            "game_id": "y",
            "decks": [deck("elves"), deck("wizards")],
            "seat_order": [1, 0],
            "rules": {"turn_cap": 3},
            "seed": 2,
        }
    )
    assert r["end_reason"] in ("turn_cap", "win")
