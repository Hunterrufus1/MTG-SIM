from pathlib import Path

from app.decks.parser import parse_decklist
from app.runs import archetypes
from app.runs.archetypes import SeatPlay, noncombat_win, pairs, play_stats, summarize

DECKS_DIR = Path(__file__).resolve().parents[2] / "data" / "decks"


def _cast(seat: int, active: int, cid: int, name: str, copy: bool = False) -> list[dict]:
    evs: list[dict] = []
    if not copy:
        evs.append({"type": "zone_change", "card": {"card": name, "id": cid}, "from": "Hand", "to": "Stack"})
    evs.append({"type": "spell_cast", "seat": seat, "active": active, "source": {"card": name, "id": cid}})
    return evs


def test_play_stats_counts_spells_storm_and_held_cards() -> None:
    events = [
        {"type": "turn_start", "seat": 0},
        *_cast(0, 0, 1, "Opt"),
        *_cast(0, 0, 2, "Lightning Bolt"),
        *_cast(0, 0, 3, "Grapeshot"),
        {
            "type": "ability_activated",
            "seat": 0,
            "source": {"id": 3},
            "text": "Storm (When you cast this spell",
        },
        *_cast(0, 0, 30, "Grapeshot", copy=True),  # copies are not cast
        *_cast(0, 0, 31, "Grapeshot", copy=True),
        {
            "type": "end_step_snapshot",
            "active": 0,
            "board": [
                {
                    "seat": 0,
                    "untapped_lands": 3,
                    "hand": [
                        {"card": "Windfall", "cmc": 3},  # castable, held
                        {"card": "Negate", "cmc": 2, "instant_speed": True},  # held up on purpose
                        {"card": "Big Thing", "cmc": 7},  # too dear
                        {"card": "Island", "cmc": 0, "land": True},
                    ],
                },
                {"seat": 1, "untapped_lands": 5, "hand": [{"card": "Opt", "cmc": 1}]},  # not their turn
            ],
        },
        {"type": "turn_start", "seat": 1},
        *_cast(1, 1, 4, "Mind's Desire"),
        {
            "type": "ability_activated",
            "seat": 1,
            "source": {"id": 4},
            "text": "Storm (When you cast this spell",
        },
        *_cast(0, 1, 5, "Counterspell"),  # on the other player's turn: storm count yes, own-turn spells no
    ]
    out = play_stats(events)
    assert out[0].turns == 1 and out[1].turns == 1
    assert out[0].spells == 3  # Opt, Bolt, Grapeshot; not the copies, not the Counterspell
    assert out[0].storm_before == [2]
    assert out[1].storm_before == [0]  # first spell of the turn: no copies
    assert out[0].unused_lands == 3 and out[0].castable_held == 1
    assert out[1].unused_lands == 0


def test_noncombat_win() -> None:
    combat = {
        "players": [
            {"won": True},
            {
                "won": False,
                "elimination_order": 1,
                "elimination_cause": "LifeReachedZero",
                "last_loss_combat": True,
            },
        ]
    }
    drain = {
        "players": [
            {"won": True},
            {
                "won": False,
                "elimination_order": 1,
                "elimination_cause": "LifeReachedZero",
                "last_loss_combat": False,
            },
        ]
    }
    alt = {"players": [{"won": True}, {"won": False, "elimination_order": 1, "elimination_cause": "Milled"}]}
    assert not noncombat_win(combat) and noncombat_win(drain) and noncombat_win(alt)


def test_summarize_maps_slots_to_decks() -> None:
    def game(i: int, j: int, winner_slot: int | None, seat_of_slot0: int, combat: bool = True) -> dict:
        players = [
            {"seat": seat_of_slot0, "slot": 0, "won": winner_slot == 0},
            {"seat": 1 - seat_of_slot0, "slot": 1, "won": winner_slot == 1},
        ]
        for p in players:
            if not p["won"]:
                p.update(elimination_order=1, elimination_cause="LifeReachedZero", last_loss_combat=combat)
        play = {seat_of_slot0: SeatPlay(turns=10, spells=20), 1 - seat_of_slot0: SeatPlay(turns=10, spells=5)}
        if winner_slot is None:
            for p in players:
                p["won"] = False
        return {"decks": (i, j), "result": {"winner_slot": winner_slot, "players": players}, "play": play}

    games = [
        game(0, 1, 0, 0),
        game(0, 1, 0, 1, combat=False),  # seats swapped; deck 0 wins without combat
        game(0, 2, 1, 0),
        game(1, 2, None, 0),  # a draw
    ]
    s = summarize(["a", "b", "c"], ["x", "y", "z"], games, "v", 1, 2)
    by = {d["deck"]: d for d in s["decks"]}
    assert (by["a"]["wins"], by["a"]["games"], by["a"]["noncombat_wins"]) == (2, 3, 1)
    assert (by["b"]["wins"], by["b"]["games"]) == (0, 3)
    assert (by["c"]["wins"], by["c"]["games"]) == (1, 2)
    assert by["a"]["spells_per_turn"] == 2.0  # slot 0 of its games, whatever seat it sat in
    assert s["draws"] == 1 and s["games"] == 4
    assert s["decks"][0]["deck"] == "a"
    assert s["spread"]["max_minus_min"] == round(2 / 3, 4)
    assert {"decks": ["a", "b"], "wins": [2, 0]} in s["head_to_head"]
    assert archetypes.compare(s, s)[1].endswith(f"{s['spread']['max_minus_min']}")
    assert archetypes.lines(s)[0].startswith("Deck")


def test_round_robin_and_decks() -> None:
    assert len(pairs(8)) == 28 and pairs(3) == [(0, 1), (0, 2), (1, 2)]
    assert archetypes.pair_seed(10, 1, 2) != archetypes.pair_seed(10, 2, 1)
    assert len(archetypes.DECKS) == 8
    for path in archetypes.deck_paths(DECKS_DIR):
        deck = parse_decklist(path.read_text(encoding="utf-8"), name=path.stem)
        assert not deck.errors, (path.name, deck.errors)
        assert len(deck.commanders) + sum(c.qty for c in deck.cards) == 100, path.name
