from app.stats.blunders import detect, per_100_turns


def cr(cid: int, power: int, tapped: bool = False, sick: bool = False) -> dict:
    return {"card": f"c{cid}", "id": cid, "power": power, "tapped": tapped, "sick": sick}


def snapshot(kind: str, me: dict, opp: dict, life: list[int]) -> dict:
    return {"type": kind, "turn": 3, "phase": "combat_begin", "board": [me, opp], "state": {"life": life}}


def p(seat: int, creatures: list[dict], lands: int = 0, hand: list[dict] | None = None) -> dict:
    return {"seat": seat, "creatures": creatures, "untapped_lands": lands, "hand": hand or []}


def test_missed_lethal() -> None:
    events = [
        {"type": "turn_start", "seat": 0, "turn": 3},
        snapshot("combat_snapshot", p(0, [cr(1, 3), cr(2, 3)]), p(1, []), [40, 5]),
        {"type": "attack", "seat": 0, "attackers": [{"card": {"id": 1}, "defender_seat": 1}]},
        {"type": "game_end"},
    ]
    b = detect(events)
    assert b.by_seat[0]["missed_lethal"] == 1


def test_taking_lethal_is_not_a_blunder() -> None:
    events = [
        {"type": "turn_start", "seat": 0, "turn": 3},
        snapshot("combat_snapshot", p(0, [cr(1, 3), cr(2, 3)]), p(1, []), [40, 5]),
        {
            "type": "attack",
            "seat": 0,
            "attackers": [{"card": {"id": 1}, "defender_seat": 1}, {"card": {"id": 2}, "defender_seat": 1}],
        },
        {"type": "game_end"},
    ]
    assert detect(events).by_seat.get(0, {}).get("missed_lethal", 0) == 0


def test_blockers_or_sickness_mean_no_lethal_available() -> None:
    blocked = [
        {"type": "turn_start", "seat": 0, "turn": 3},
        snapshot("combat_snapshot", p(0, [cr(1, 6)]), p(1, [cr(9, 1)]), [40, 5]),
        {"type": "game_end"},
    ]
    sick = [
        {"type": "turn_start", "seat": 0, "turn": 3},
        snapshot("combat_snapshot", p(0, [cr(1, 6, sick=True)]), p(1, []), [40, 5]),
        {"type": "game_end"},
    ]
    assert not detect(blocked).by_seat
    assert not detect(sick).by_seat


def test_unused_mana() -> None:
    hand = [
        {"card": "Bear", "cmc": 2, "land": False, "instant_speed": False},
        {"card": "Bolt", "cmc": 1, "land": False, "instant_speed": True},
    ]
    events = [
        {"type": "turn_start", "seat": 1, "turn": 2},
        {
            "type": "end_step_snapshot",
            "turn": 2,
            "board": [p(1, [], lands=3, hand=hand)],
            "state": {"life": [40, 40]},
        },
        {"type": "turn_start", "seat": 0, "turn": 3},
        {
            "type": "end_step_snapshot",
            "turn": 3,
            "board": [p(0, [], lands=1, hand=[hand[0]])],
            "state": {"life": [40, 40]},
        },
    ]
    b = detect(events)
    assert b.by_seat[1]["unused_mana"] == 1
    assert 0 not in b.by_seat  # 1 land, 2-drop: not castable


def test_bad_attack() -> None:
    events = [
        {"type": "turn_start", "seat": 0, "turn": 4},
        snapshot("combat_snapshot", p(0, [cr(1, 2)]), p(1, [cr(9, 4)]), [40, 40]),
        {"type": "attack", "seat": 0, "attackers": [{"card": {"id": 1}, "defender_seat": 1}]},
        {"type": "block", "seat": 1, "blocks": [{"attacker": {"id": 1}, "blocker": {"id": 9}}]},
        {
            "type": "zone_change",
            "phase": "combat_damage",
            "from": "Battlefield",
            "to": "Graveyard",
            "card": {"id": 1},
        },
        {"type": "turn_start", "seat": 1, "turn": 4},
    ]
    assert detect(events).by_seat[0]["bad_attack"] == 1


def test_trade_is_not_a_bad_attack() -> None:
    events = [
        {"type": "turn_start", "seat": 0, "turn": 4},
        {"type": "attack", "seat": 0, "attackers": [{"card": {"id": 1}, "defender_seat": 1}]},
        {"type": "block", "seat": 1, "blocks": [{"attacker": {"id": 1}, "blocker": {"id": 9}}]},
        {
            "type": "zone_change",
            "phase": "combat_damage",
            "from": "Battlefield",
            "to": "Graveyard",
            "card": {"id": 1},
        },
        {
            "type": "zone_change",
            "phase": "combat_damage",
            "from": "Battlefield",
            "to": "Graveyard",
            "card": {"id": 9},
        },
        {"type": "game_end"},
    ]
    assert not detect(events).by_seat


def test_per_100_turns_maps_seats_to_slots() -> None:
    events = [
        {"type": "turn_start", "seat": 0, "turn": 1},
        {"type": "turn_start", "seat": 1, "turn": 1},
        {
            "type": "end_step_snapshot",
            "turn": 1,
            "board": [
                p(1, [], lands=5, hand=[{"card": "X", "cmc": 3, "land": False, "instant_speed": False}])
            ],
            "state": {"life": [40, 40]},
        },
    ]
    gb = detect(events)
    rates = per_100_turns([([1, 0], gb)], 2)  # seat 1 holds slot 0
    assert rates[0]["counts"]["unused_mana"] == 1 and rates[0]["turns"] == 1
    assert rates[0]["per_100_turns"]["unused_mana"] == 100.0
    assert rates[1]["total_per_100_turns"] == 0.0


def test_unused_mana_ignores_mana_held_for_interaction() -> None:
    bear = {"card": "Bear", "cmc": 2, "land": False, "instant_speed": False}
    counter = {"card": "Counterspell", "cmc": 2, "land": False, "instant_speed": True}
    flash = {"card": "Ambush Viper", "cmc": 2, "land": False, "instant_speed": True}

    def end_step(seat: int, turn: int, lands: int, hand: list[dict[str, object]]) -> list[dict[str, object]]:
        return [
            {"type": "turn_start", "seat": seat, "turn": turn},
            {
                "type": "end_step_snapshot",
                "turn": turn,
                "board": [p(seat, [], lands=lands, hand=hand)],
                "state": {"life": [40, 40]},
            },
        ]

    # 3 lands, a counterspell held up: the bear no longer fits in the 1 spare mana.
    assert not detect(end_step(0, 2, 3, [bear, counter])).by_seat
    # Flash creatures count as held-up interaction too.
    assert not detect(end_step(0, 2, 2, [bear, flash])).by_seat
    # 4 lands: room for both, so holding the bear is still a blunder.
    b = detect(end_step(0, 2, 4, [bear, counter]))
    assert b.by_seat[0]["unused_mana"] == 1
    assert "2 held up" in b.examples[0]["detail"]
    # An instant too dear to cast holds nothing up.
    dear = {"card": "Cyclonic Rift", "cmc": 7, "land": False, "instant_speed": True}
    assert detect(end_step(0, 2, 3, [bear, dear])).by_seat[0]["unused_mana"] == 1
