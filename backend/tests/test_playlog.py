"""The public play log: readable lines, and nothing a player couldn't see at the table."""

import json
import zlib
from typing import Any

from conftest import Env
from test_api_runs import make_decks, play, start

from app.runs.playlog import public_log

NAMES = ["Elves", "Dragons"]
HIDDEN = "Secret Tutor Target"


def card(name: str, owner: int, **extra: Any) -> dict[str, Any]:
    # a fixed id per name: hash() changes each run (PYTHONHASHSEED); names sharing an id mixed up cards
    return {"card": name, "id": zlib.crc32(name.encode()), "owner": owner, **extra}


EVENTS: list[dict[str, Any]] = [
    {"type": "game_start", "turn": 0, "starting_seat": 0, "state": {"life": [40, 40]}},
    {"type": "draw", "turn": 0, "seat": 0, "card": card(HIDDEN, 0), "from": "Library", "to": "Hand"},
    {"type": "mulligan", "turn": 0, "seat": 1},
    {"type": "zone_change", "turn": 0, "card": card(HIDDEN, 1), "from": "Hand", "to": "Library"},
    {"type": "turn_start", "turn": 1, "seat": 0, "state": {"life": [40, 40]}},
    {"type": "draw", "turn": 1, "seat": 0, "card": card(HIDDEN, 0), "from": "Library", "to": "Hand"},
    {"type": "land_played", "turn": 1, "seat": 0, "card": card("Forest", 0, land=True)},
    {"type": "zone_change", "turn": 1, "card": card("Forest", 0), "from": "Hand", "to": "Battlefield"},
    {
        "type": "spell_cast",
        "turn": 1,
        "source": card("Llanowar Elves", 0),
        "text": "Llanowar Elves - Creature",
    },
    {
        "type": "zone_change",
        "turn": 1,
        "card": card("Llanowar Elves", 0),
        "from": "Stack",
        "to": "Battlefield",
    },
    {
        "type": "ability_activated",
        "turn": 1,
        "source": card("Tutor Land", 0),
        "text": "Search your library for a card. [Zone Changer: Tutor Land (5)]",
    },
    {"type": "zone_change", "turn": 1, "card": card(HIDDEN, 0), "from": "Library", "to": "Hand"},
    {"type": "combat_snapshot", "turn": 1, "board": [{"seat": 0, "hand": [{"card": HIDDEN}]}]},
    {"type": "end_step_snapshot", "turn": 1, "board": [{"seat": 1, "hand": [{"card": HIDDEN}]}]},
    {"type": "turn_start", "turn": 1, "seat": 1, "state": {"life": [40, 40]}},
    {
        "type": "spell_cast",
        "turn": 1,
        "source": card("Shivan Dragon", 1, commander=True),
        "text": "Shivan Dragon",
    },
    {
        "type": "attack",
        "turn": 1,
        "seat": 1,
        "attackers": [{"card": card("Shivan Dragon", 1), "defender_seat": 0}],
    },
    {
        "type": "block",
        "turn": 1,
        "seat": 0,
        "blocks": [{"attacker": card("Shivan Dragon", 1), "blocker": card("Llanowar Elves", 0)}],
    },
    {
        "type": "zone_change",
        "turn": 1,
        "card": card("Llanowar Elves", 0),
        "from": "Battlefield",
        "to": "Graveyard",
    },
    {
        "type": "damage",
        "turn": 1,
        "source": card("Shivan Dragon", 1),
        "target": {"player": 0},
        "amount": 5,
        "combat": True,
    },
    {"type": "life_change", "turn": 1, "seat": 0, "from": 40, "to": 35},
    {"type": "life_change", "turn": 1, "seat": 1, "from": 40, "to": 43},
    {"type": "zone_change", "turn": 1, "card": card("Lightning Bolt", 1), "from": "Hand", "to": "Graveyard"},
    {"type": "zone_change", "turn": 1, "card": card("Face Down", 1), "from": "Library", "to": "Exile"},
    {"type": "zone_change", "turn": 1, "card": card("Dragon's Effect", 1), "to": "Command"},
    {"type": "bridge_warning", "turn": 1, "message": HIDDEN},
    {"type": "player_eliminated", "turn": 1, "seat": 0, "cause": "CommanderDamage", "by_seat": 1},
    {"type": "game_end", "turn": 1, "end_reason": "win", "winner_seat": 1},
]


def lines(log: dict[str, Any]) -> list[str]:
    return [ln["text"] for t in log["turns"] for ln in t["lines"]]


def test_public_log_reads_like_a_game() -> None:
    log = public_log(EVENTS, NAMES)
    assert log["winner_seat"] == 1
    assert [t["kind"] for t in log["turns"]] == ["setup", "turn", "turn"]
    assert lines(log) == [
        "Elves goes first. Everyone draws an opening hand.",
        "Dragons mulligans",
        "Elves draws 1 card",
        "Elves plays Forest",
        "Elves casts Llanowar Elves",
        "Tutor Land: Search your library for a card.",
        "Dragons casts Shivan Dragon (commander)",
        "Dragons attacks Elves with Shivan Dragon",
        "Llanowar Elves blocks Shivan Dragon",
        "Llanowar Elves goes to the graveyard",
        "Shivan Dragon deals 5 combat damage to Elves",
        "Dragons gains 3 life (40 → 43)",
        "Lightning Bolt is discarded",
        "Elves is eliminated (21 commander damage), last hit by Dragons",
        "Dragons wins",
    ]
    assert log["turns"][1]["life"] == [40, 40] and log["turns"][1]["active"] == 0


def test_first_strike_damage_is_named() -> None:
    """A player killed by first strike loses before their lifelink blocker deals damage: the log says why."""
    knight = card("White Knight", 1)
    hit = {"type": "damage", "turn": 1, "source": knight, "target": {"player": 0}, "amount": 2}
    events = [
        {"type": "turn_start", "turn": 1, "seat": 1, "state": {"life": [2, 40]}},
        {**hit, "combat": True, "phase": "combat_first_strike_damage"},
        {**hit, "combat": True, "phase": "combat_damage"},
        {**hit, "combat": False, "phase": "combat_first_strike_damage"},
    ]
    assert lines(public_log(events, NAMES)) == [
        "White Knight deals 2 first-strike combat damage to Elves",
        "White Knight deals 2 combat damage to Elves",
        "White Knight deals 2 damage to Elves",
    ]


def test_caster_is_who_cast_it_not_the_owner() -> None:
    """Tinybones lets seat 1 cast seat 0's exiled card: the log names seat 1 (KI-20)."""
    events = [
        {"type": "game_start", "turn": 0, "starting_seat": 1, "state": {"life": [40, 40]}},
        {"type": "turn_start", "turn": 1, "seat": 1, "state": {"life": [40, 40]}},
        {
            "type": "spell_cast",
            "turn": 1,
            "seat": 1,
            "source": card("Authority of the Consuls", 0),
            "text": "",
        },
        {"type": "ability_activated", "turn": 1, "seat": 1, "source": card("Stolen Bear", 0), "text": ""},
        # older logs have no caster seat: fall back to the owner
        {"type": "spell_cast", "turn": 1, "source": card("Llanowar Elves", 0), "text": ""},
    ]
    assert lines(public_log(events, NAMES))[-3:] == [
        "Dragons casts Authority of the Consuls",
        "Stolen Bear uses an ability",
        "Elves casts Llanowar Elves",
    ]
    log = public_log(events, NAMES)
    seats = [ln.get("seat") for t in log["turns"] for ln in t["lines"]][-3:]
    assert seats == [1, 1, 0]


def test_public_log_never_names_hidden_cards() -> None:
    out = json.dumps(public_log(EVENTS, NAMES))
    assert HIDDEN not in out
    assert "Face Down" not in out  # exile from the library can be face down
    assert "Effect" not in out


def test_game_log_route(env: Env) -> None:
    c = env.sign_in()
    run = start(c, make_decks(c, 2), games=10).json()
    assert play(env, run["id"]) == "finished"
    got = c.get(f"/runs/{run['id']}/games/0/log").json()
    assert got["available"] is True
    assert all(s["name"] == f"D{s['slot']}" for s in got["seats"])
    names = {s["seat"]: s["name"] for s in got["seats"]}
    assert set(names.values()) == {"D0", "D1"}
    assert [t["kind"] for t in got["turns"]] == ["turn"]
    assert "Spell" not in json.dumps(got)  # the fake engine's drawn cards stay hidden
    assert c.get(f"/runs/{run['id']}/games/99/log").status_code == 404
    listed = c.get(f"/runs/{run['id']}/games").json()
    assert listed["total"] == 10 and [g["index"] for g in listed["games"]] == list(range(10))


def test_opening_hands_stay_hidden() -> None:
    # the bridge logs every kept opening hand for mulligan stats; the public log must not show it
    events = [
        *EVENTS[:1],
        {
            "type": "opening_hands",
            "turn": 0,
            "players": [{"seat": 0, "mulligans": 1, "cards": ["Secret Tutor"], "size": 1, "lands": 0}],
        },
        *EVENTS[1:],
    ]
    out = json.dumps(public_log(events, NAMES))
    assert "Secret Tutor" not in out
    assert out == json.dumps(public_log(EVENTS, NAMES))


def test_abilities_name_their_targets() -> None:
    reaper = card("The Reaper, King No More", 0)
    events = [
        {"type": "turn_start", "turn": 1, "seat": 0, "state": {"life": [40, 40]}},
        {
            "type": "ability_activated",
            "turn": 1,
            "seat": 0,
            "source": reaper,
            "text": "When The Reaper enters, put a -1/-1 counter on each of up to two target creatures.",
            "targets": "Grizzly Bears (12)",
        },
    ]
    assert lines(public_log(events, NAMES))[-1].endswith("(targeting Grizzly Bears (12))")
