"""The replay board: right after each log line, hands hidden unless the owner asks, small diffs."""

import json
from typing import Any

from conftest import Env
from test_api_runs import make_decks, play, start
from test_playlog import EVENTS, HIDDEN, NAMES, card, lines

from app.runs.playlog import public_log
from app.runs.replay import full_boards, replay

COMMANDERS = [["Lathril"], ["Shivan Dragon"]]


def names_in(board: dict[str, Any], cards: dict[str, Any], seat: int, zone: str) -> list[str]:
    return [cards[str(r)]["name"] for r in board["seats"][seat][zone]]


def test_one_step_per_log_line_with_the_board_after_it() -> None:
    r = replay(EVENTS, NAMES, COMMANDERS)
    assert [s["text"] for s in r["steps"]] == lines(public_log(EVENTS, NAMES))
    boards = full_boards(r["steps"])
    by_text = {s["text"]: b for s, b in zip(r["steps"], boards, strict=True)}
    cards = r["cards"]

    first = boards[0]
    assert names_in(first, cards, 0, "cz") == ["Lathril"] and names_in(first, cards, 1, "cz") == [
        "Shivan Dragon"
    ]
    assert first["seats"][0]["hand"] == 1 and first["seats"][1]["hand"] == 0

    forest = by_text["Elves plays Forest"]
    assert names_in(forest, cards, 0, "bf") == ["Forest"]
    assert names_in(by_text["Elves casts Llanowar Elves"], cards, 0, "bf") == ["Forest", "Llanowar Elves"]
    assert cards[str(card("Llanowar Elves", 0)["id"])]["kind"] == "creature"

    died = by_text["Llanowar Elves goes to the graveyard"]
    assert names_in(died, cards, 0, "gy") == ["Llanowar Elves"]
    assert names_in(died, cards, 0, "bf") == ["Forest"]
    assert died["life"] == [40, 40]
    assert by_text["Dragons gains 3 life (40 → 43)"]["life"] == [35, 43]

    last = boards[-1]
    assert names_in(last, cards, 1, "gy") == ["Lightning Bolt"]
    face_down = [cards[str(r)] for r in last["seats"][1]["ex"]]
    assert face_down == [{"name": None, "owner": 1, "face_down": True}]
    assert last["seats"][0]["out"] is True and last["seats"][1]["out"] is False


def test_hands_are_counts_unless_asked() -> None:
    hidden = json.dumps(replay(EVENTS, NAMES, COMMANDERS))
    assert HIDDEN not in hidden and "Face Down" not in hidden and "Effect" not in hidden
    shown = replay(EVENTS, NAMES, COMMANDERS, hands=True)
    boards = full_boards(shown["steps"])
    hand = boards[-1]["seats"][0]["hand"]
    assert isinstance(hand, list) and HIDDEN in [shown["cards"][str(r)]["name"] for r in hand]


def test_tokens_vanish_and_commanders_keep_their_place() -> None:
    token = card("Elf Warrior Token", 0)
    lathril = card("Lathril", 0, commander=True)
    events = [
        {"type": "game_start", "turn": 0, "starting_seat": 0, "state": {"life": [40, 40]}},
        {"type": "turn_start", "turn": 1, "seat": 0, "state": {"life": [40, 40]}},
        {"type": "zone_change", "turn": 1, "card": lathril, "from": "Command", "to": "Stack"},
        {"type": "spell_cast", "turn": 1, "source": lathril, "text": "Lathril - Legendary Creature 2 / 3"},
        {"type": "zone_change", "turn": 1, "card": lathril, "from": "Stack", "to": "Battlefield"},
        {"type": "zone_change", "turn": 1, "card": token, "to": "Battlefield"},
        {"type": "zone_change", "turn": 1, "card": token, "from": "Battlefield", "to": "Hand"},
        {"type": "zone_change", "turn": 1, "card": lathril, "from": "Battlefield", "to": "Graveyard"},
        {"type": "zone_change", "turn": 1, "card": lathril, "from": "Graveyard", "to": "Command"},
    ]
    r = replay(events, NAMES, COMMANDERS)
    boards = full_boards(r["steps"])
    created = next(b for s, b in zip(r["steps"], boards, strict=True) if "is created" in s["text"])
    assert names_in(created, r["cards"], 0, "bf") == ["Lathril", "Elf Warrior Token"]
    assert r["cards"][str(lathril["id"])]["pt"] == "2/3"
    end = boards[-1]
    assert names_in(end, r["cards"], 0, "cz") == ["Lathril"]
    assert end["seats"][0]["bf"] == [] and end["seats"][0]["hand"] == 0


def test_steps_carry_only_what_changed() -> None:
    r = replay(EVENTS, NAMES, COMMANDERS)
    assert set(r["steps"][0]["board"]) >= {"life", "seats"}
    quiet = [s for s in r["steps"] if s["text"] == "Dragons mulligans"][0]
    assert "life" not in quiet["board"]


def test_replay_routes(env: Env) -> None:
    c = env.sign_in()
    run = start(c, make_decks(c, 2), games=10).json()
    assert play(env, run["id"]) == "finished"
    got = c.get(f"/runs/{run['id']}/games/0/replay").json()
    assert got["available"] and got["hands"] is False and got["steps"]
    assert all(isinstance(z["hand"], int) for z in full_boards(got["steps"])[-1]["seats"])
    assert "Spell" not in json.dumps(got)  # the fake engine's drawn cards stay hidden

    mine = c.get(f"/runs/{run['id']}/games/0/replay?hands=true").json()
    assert mine["hands"] is True and "Spell" in json.dumps(mine)

    assert c.get(f"/runs/{run['id']}/games/99/replay").status_code == 404


def test_a_move_logged_before_its_line_belongs_to_that_line() -> None:
    # Forge logs some moves just before the event a line describes: the land's zone change, then land_played
    forest = card("Forest", 0, land=True)
    events = [
        {"type": "game_start", "turn": 0, "starting_seat": 0, "state": {"life": [40, 40]}},
        {"type": "draw", "turn": 0, "seat": 0, "card": forest, "from": "Library", "to": "Hand"},
        {"type": "mulligan", "turn": 0, "seat": 0},
        {"type": "turn_start", "turn": 1, "seat": 0, "state": {"life": [40, 40]}},
        {"type": "zone_change", "turn": 1, "card": forest, "from": "Hand", "to": "Battlefield"},
        {"type": "land_played", "turn": 1, "seat": 0, "card": forest},
    ]
    r = replay(events, NAMES, COMMANDERS)
    boards = full_boards(r["steps"])
    assert [s["text"] for s in r["steps"]] == [
        "Elves goes first. Everyone draws an opening hand.",
        "Elves mulligans",
        "Elves plays Forest",
    ]
    assert boards[1]["seats"][0]["bf"] == [] and boards[1]["seats"][0]["hand"] == 1
    assert names_in(boards[2], r["cards"], 0, "bf") == ["Forest"] and boards[2]["seats"][0]["hand"] == 0


def test_stolen_cards_sit_under_their_controller() -> None:
    """Tinybones casts Elves' exiled card, then a control change and an older log's snapshot (KI-F14)."""
    auth = card("Authority of the Consuls", 0)
    bear = card("Grizzly Bears", 0)
    old = card("Old Thief Target", 0)
    events: list[dict[str, Any]] = [
        {"type": "game_start", "turn": 0, "starting_seat": 1, "state": {"life": [40, 40]}},
        {"type": "turn_start", "turn": 1, "seat": 1, "state": {"life": [40, 40]}},
        {"type": "zone_change", "turn": 1, "card": auth, "from": "Exile", "to": "Stack", "seat": 1},
        {"type": "spell_cast", "turn": 1, "seat": 1, "source": auth, "text": "Authority of the Consuls"},
        {"type": "zone_change", "turn": 1, "card": auth, "from": "Stack", "to": "Battlefield", "seat": 1},
        {"type": "zone_change", "turn": 1, "card": bear, "from": "Graveyard", "to": "Battlefield", "seat": 0},
        {"type": "control_change", "turn": 1, "card": bear, "seat": 1, "from_seat": 0},
        # a log from before control changes were logged: only the snapshot knows who controls it
        {"type": "zone_change", "turn": 1, "card": old, "from": "Graveyard", "to": "Battlefield"},
        {
            "type": "end_step_snapshot",
            "turn": 1,
            "board": [{"seat": 1, "creatures": [{"card": "Old Thief Target", "id": old["id"], "power": 2}]}],
        },
        {"type": "game_end", "turn": 1, "winner_seat": 1, "end_reason": "win"},
    ]
    r = replay(events, NAMES, [[], []])
    texts = [s["text"] for s in r["steps"]]
    assert "Dragons casts Authority of the Consuls" in texts
    assert "Grizzly Bears returns to the battlefield from the graveyard" in texts
    assert "Dragons gains control of Grizzly Bears" in texts
    last = full_boards(r["steps"])[-1]
    assert sorted(names_in(last, r["cards"], 1, "bf")) == [
        "Authority of the Consuls",
        "Grizzly Bears",
        "Old Thief Target",
    ]
    assert names_in(last, r["cards"], 0, "bf") == []
    assert r["cards"][str(auth["id"])]["owner"] == 0  # still Elves' card


def test_a_dead_players_cards_leave_with_them() -> None:
    """Forge logs no moves for the cards a dead player owns, stolen or not (KI-F40)."""
    angel, bears, tomb = card("Serra Angel", 1), card("Grizzly Bears", 1), card("Entomb", 1)
    giant, wurm, held = card("Hill Giant", 2), card("Craw Wurm", 2), card("Island", 1)
    life = {"life": [40, 40, 40]}

    def enters(c: dict[str, Any], seat: int) -> dict[str, Any]:
        return {
            "type": "zone_change",
            "turn": 1,
            "card": c,
            "from": "Hand",
            "to": "Battlefield",
            "seat": seat,
        }

    events: list[dict[str, Any]] = [
        {"type": "game_start", "turn": 0, "starting_seat": 0, "state": life},
        {"type": "draw", "turn": 0, "seat": 1, "card": held, "from": "Library", "to": "Hand"},
        {"type": "turn_start", "turn": 1, "seat": 0, "state": life},
        enters(angel, 1),
        enters(giant, 2),
        {"type": "zone_change", "turn": 1, "card": tomb, "from": "Hand", "to": "Graveyard", "seat": 1},
        enters(bears, 0),  # seat 1's card, under seat 0's control
        enters(wurm, 1),
        {"type": "control_change", "turn": 1, "card": angel, "seat": 0, "from_seat": 1},
        {"type": "control_change", "turn": 1, "card": giant, "seat": 1, "from_seat": 2},
        {"type": "player_eliminated", "turn": 1, "seat": 1, "cause": "LifeReachedZero"},
        {"type": "control_change", "turn": 1, "card": giant, "seat": 2, "from_seat": 1},
        {"type": "zone_change", "turn": 1, "card": wurm, "from": "Battlefield", "to": "Exile", "seat": 2},
        {"type": "turn_start", "turn": 1, "seat": 2, "state": life},
        # the last loss ends the game, so the final board stays up
        {"type": "player_eliminated", "turn": 1, "seat": 2, "cause": "LifeReachedZero"},
        {"type": "game_end", "turn": 1, "winner_seat": 0, "end_reason": "win"},
    ]
    r = replay(events, ["Elves", "Dragons", "Wizards"], [[], ["Shivan Dragon"], []])
    boards = full_boards(r["steps"])
    texts = [s["text"] for s in r["steps"]]
    before = boards[next(i for i, t in enumerate(texts) if "is eliminated" in t) - 1]
    assert sorted(names_in(before, r["cards"], 0, "bf")) == ["Grizzly Bears", "Serra Angel"]
    assert sorted(names_in(before, r["cards"], 1, "bf")) == ["Craw Wurm", "Hill Giant"]
    assert before["seats"][1]["hand"] == 1
    last = boards[-1]
    assert names_in(last, r["cards"], 0, "bf") == []
    assert last["seats"][1] == {"bf": [], "gy": [], "ex": [], "cz": [], "hand": 0, "out": True}
    assert names_in(last, r["cards"], 2, "bf") == ["Hill Giant"]
    assert names_in(last, r["cards"], 2, "ex") == ["Craw Wurm"]


def test_entering_under_another_players_control_says_so() -> None:
    zombie = card("Gravedigger Target", 0)
    events = [
        {"type": "game_start", "turn": 0, "starting_seat": 1, "state": {"life": [40, 40]}},
        {"type": "turn_start", "turn": 1, "seat": 1, "state": {"life": [40, 40]}},
        {
            "type": "zone_change",
            "turn": 1,
            "card": zombie,
            "from": "Graveyard",
            "to": "Battlefield",
            "seat": 1,
        },
    ]
    log = public_log(events, NAMES)
    assert (
        lines(log)[-1]
        == "Gravedigger Target returns to the battlefield from the graveyard under the control of Dragons"
    )
    assert log["turns"][-1]["lines"][-1]["seat"] == 1


def test_threat_scores_come_from_each_turn_start() -> None:
    events = [
        {**e, "threats": {"0": 300, "1": 180}} if e.get("type") == "turn_start" and i == first else e
        for first in [next(i for i, e in enumerate(EVENTS) if e.get("type") == "turn_start")]
        for i, e in enumerate(EVENTS)
    ]
    boards = full_boards(replay(events, NAMES, COMMANDERS)["steps"])
    assert boards[0]["threat"] == {} or boards[0]["threat"] == {"0": 300, "1": 180}
    assert boards[-1]["threat"] == {"0": 300, "1": 180}
    # logs from before the bridge scored threats have none
    assert full_boards(replay(EVENTS, NAMES, COMMANDERS)["steps"])[-1]["threat"] == {}


def test_opening_hands_event_changes_nothing() -> None:
    hands = {
        "type": "opening_hands",
        "turn": 0,
        "players": [{"seat": 0, "mulligans": 0, "cards": ["Secret Tutor"], "size": 1, "lands": 0}],
    }
    with_hands = replay([EVENTS[0], hands, *EVENTS[1:]], NAMES, COMMANDERS)
    assert "Secret Tutor" not in json.dumps(with_hands)
    assert with_hands == replay(EVENTS, NAMES, COMMANDERS)


def test_counters_and_static_abilities_change_power_and_toughness() -> None:
    """card_stats carries the current P/T: -1/-1 counters (The Reaper) and base toughness 1 (Maha)."""
    bear = card("Grizzly Bears", 1)
    maha = card("Maha, Its Feathers Night", 0)
    events: list[dict[str, Any]] = [
        {"type": "game_start", "turn": 0, "starting_seat": 0, "state": {"life": [40, 40]}},
        {"type": "turn_start", "turn": 1, "seat": 0, "state": {"life": [40, 40]}},
        {"type": "zone_change", "turn": 1, "card": bear, "from": "Graveyard", "to": "Battlefield", "seat": 1},
        {"type": "spell_cast", "turn": 1, "seat": 0, "source": maha, "text": "Maha - Creature 6 / 5"},
        {"type": "zone_change", "turn": 1, "card": maha, "from": "Stack", "to": "Battlefield", "seat": 0},
        {"type": "card_stats", "turn": 1, "card": bear, "power": 2, "toughness": 1, "counters": {}},
        {"type": "ability_activated", "turn": 1, "seat": 0, "source": maha, "text": "Put a -1/-1 counter"},
        {"type": "card_stats", "turn": 1, "card": maha, "power": 5, "toughness": 4, "counters": {"-1/-1": 1}},
    ]
    r = replay(events, NAMES, [[], []])
    boards = full_boards(r["steps"])
    assert boards[-1]["pt"] == {str(bear["id"]): "2/1", str(maha["id"]): "5/4"}
    assert boards[-1]["counters"] == {str(maha["id"]): {"-1/-1": 1}}
    assert boards[-1]["power"][str(maha["id"])] == 5
    # once it leaves the battlefield its stats are gone
    events.append({"type": "zone_change", "turn": 1, "card": maha, "from": "Battlefield", "to": "Graveyard"})
    last = full_boards(replay(events, NAMES, [[], []])["steps"])[-1]
    assert last["pt"] == {str(bear["id"]): "2/1"} and last["counters"] == {}


def test_snapshots_carry_toughness() -> None:
    bear = card("Grizzly Bears", 0)
    events: list[dict[str, Any]] = [
        {"type": "game_start", "turn": 0, "starting_seat": 0, "state": {"life": [40, 40]}},
        {"type": "turn_start", "turn": 1, "seat": 0, "state": {"life": [40, 40]}},
        {"type": "zone_change", "turn": 1, "card": bear, "from": "Graveyard", "to": "Battlefield", "seat": 0},
        {
            "type": "end_step_snapshot",
            "turn": 1,
            "board": [
                {
                    "seat": 0,
                    "creatures": [{"card": "Grizzly Bears", "id": bear["id"], "power": 3, "toughness": 4}],
                }
            ],
        },
        {"type": "game_end", "turn": 1, "winner_seat": 0, "end_reason": "win"},
    ]
    last = full_boards(replay(events, NAMES, [[], []])["steps"])[-1]
    assert last["pt"] == {str(bear["id"]): "3/4"}


def test_effects_stay_out_of_the_command_zone_and_a_cast_commander_leaves_it() -> None:
    lathril = card("Lathril", 0, commander=True)
    regen = card("Rhys the Exiled (372)'s Regeneration", 0)  # an older log: no effect flag
    may_play = {**card("Intet, the Dreamer's Effect — May Play", 1), "effect": True}
    emblem = card("Emblem - Ob Nixilis", 1)
    events = [
        {"type": "game_start", "turn": 0, "starting_seat": 0, "state": {"life": [40, 40]}},
        {"type": "turn_start", "turn": 1, "seat": 0, "state": {"life": [40, 40]}},
        {"type": "zone_change", "turn": 1, "card": lathril, "from": "Command", "to": "Stack"},
        {"type": "spell_cast", "turn": 1, "source": lathril, "text": "Lathril - Legendary Creature 2 / 3"},
        {"type": "zone_change", "turn": 1, "card": regen, "to": "Command"},
        {"type": "zone_change", "turn": 1, "card": may_play, "to": "Command"},
        {"type": "zone_change", "turn": 1, "card": emblem, "to": "Command"},
        {"type": "zone_change", "turn": 1, "card": lathril, "from": "Stack", "to": "Battlefield"},
    ]
    r = replay(events, NAMES, COMMANDERS)
    boards = full_boards(r["steps"])
    # Lathril is never in two places: before the fix it stayed in the command zone while on the stack
    for b in boards:
        assert lathril["id"] not in b["seats"][0]["cz"]
    end = boards[-1]
    assert names_in(end, r["cards"], 0, "cz") == []
    assert names_in(end, r["cards"], 1, "cz") == ["Shivan Dragon", "Emblem - Ob Nixilis"]
    assert "Regeneration" not in json.dumps(r) and "May Play" not in json.dumps(r)
