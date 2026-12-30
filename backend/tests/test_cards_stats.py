from app.stats.cards import CardUsage, card_impact, card_usage, card_win_rates
from app.stats.model import GameSummary, PlayerSummary


def c(name: str, owner: int, cid: int, **flags: bool) -> dict:
    return {"card": name, "owner": owner, "id": cid, **flags}


def test_usage_counts_kept_hand_and_later_draws() -> None:
    events = [
        # opening hand: Sol Ring and Forest kept; Counterspell mulliganed away (back to library)
        {"type": "draw", "from": "Library", "to": "Hand", "card": c("Sol Ring", 0, 1)},
        {"type": "draw", "from": "Library", "to": "Hand", "card": c("Forest", 0, 2, land=True)},
        {"type": "draw", "from": "Library", "to": "Hand", "card": c("Counterspell", 0, 3)},
        {"type": "zone_change", "from": "Hand", "to": "Library", "card": c("Counterspell", 0, 3)},
        {"type": "draw", "from": "Library", "to": "Hand", "card": c("Bear", 1, 9)},
        {"type": "turn_start", "seat": 0},
        {"type": "draw", "from": "Library", "to": "Hand", "card": c("Llanowar Elves", 0, 4)},
        {"type": "draw", "from": "Library", "to": "Hand", "card": c("Sol Ring", 0, 1)},
        {"type": "zone_change", "from": "Command", "to": "Stack", "card": c("Lathril", 0, 5, commander=True)},
        {"type": "spell_cast", "source": c("Lathril", 0, 5, commander=True)},
        {"type": "spell_cast", "source": c("Llanowar Elves", 0, 4)},
        {"type": "draw", "from": "Library", "to": "Hand", "card": c("Kenrith", 1, 8)},
    ]
    u = card_usage(events, commanders=[["Lathril"], ["Kenrith"]])
    assert u.drawn[0] == {"Sol Ring", "Llanowar Elves"}
    assert u.drawn[1] == {"Bear"}  # Kenrith excluded by name
    assert u.cast[0] == {"Llanowar Elves"}


def test_usage_skips_a_card_an_opponent_cast() -> None:
    """Seat 1 casting seat 0's card from exile (Tinybones) isn't a cast for seat 0's deck (KI-20)."""
    events = [
        {"type": "turn_start", "seat": 1},
        {"type": "spell_cast", "seat": 1, "source": c("Authority of the Consuls", 0, 7)},
        {"type": "spell_cast", "seat": 0, "source": c("Sol Ring", 0, 1)},
    ]
    u = card_usage(events, commanders=[[], []])
    assert u.cast == {0: {"Sol Ring"}}


def game(i: int, order: tuple[int, ...], winner: int | None) -> GameSummary:
    players = tuple(
        PlayerSummary(slot=s, seat=k, mulligans=0, won=s == winner, final_life=0) for k, s in enumerate(order)
    )
    return GameSummary(i, i, order, "win", winner, 5, 5, 1, players)


def test_card_win_rates() -> None:
    games = []
    # 4 games; slot 0 draws "Ring" in games 0-2 and wins games 0 and 1 and 3
    for i, (order, winner, drew) in enumerate(
        [
            ((0, 1), 0, True),
            ((1, 0), 0, True),
            ((0, 1), 1, True),
            ((1, 0), 0, False),
        ]
    ):
        seat = order.index(0)
        u = CardUsage(drawn={seat: {"Ring"} if drew else {"Other"}}, cast={seat: {"Ring"}} if drew else {})
        games.append((game(i, order, winner), u))
    rows = card_win_rates(games, 2, min_games=3)
    ring = next(r for r in rows[0] if r.card == "Ring")
    assert (ring.games_drawn, ring.wins_when_drawn) == (3, 2)
    assert ring.rate_not_drawn.successes == 1 and ring.rate_not_drawn.trials == 1
    assert abs(ring.delta - (2 / 3 - 1.0)) < 1e-9
    assert not ring.low_sample
    other = next(r for r in rows[0] if r.card == "Other")
    assert other.low_sample and other.games_drawn == 1
    assert rows[0][0].card == "Ring"  # most drawn first
    assert rows[1] == []
    impact = card_impact(rows[0], deck_rate=0.75, min_games=3)
    assert impact[0]["card"] == "Ring" and abs(impact[0]["impact"] - (2 / 3 - 0.75)) < 1e-9


def test_card_impact_verdicts_and_badges() -> None:
    from app.stats.cards import CardRow
    from app.stats.core import wilson

    def row(name: str, wins: int, cast: int) -> CardRow:
        r = wilson(wins, cast)
        return CardRow(name, cast, wins, r, wilson(0, 0), 0.0, cast, r, False)

    rows = [row("Bolt", 90, 120), row("Brick", 5, 40), row("Maybe", 3, 6), row("Rare", 1, 2)]
    by = {x["card"]: x for x in card_impact(rows, deck_rate=0.5)}
    assert by["Bolt"]["verdict"] == "helps" and by["Bolt"]["reliability"] == "solid"
    assert by["Brick"]["verdict"] == "hurts" and by["Brick"]["reliability"] == "some"
    assert by["Maybe"]["verdict"] == "unclear" and by["Maybe"]["reliability"] == "little"
    assert "Rare" not in by  # cast in fewer than 5 games
    assert [x["card"] for x in card_impact(rows, deck_rate=0.5)][0] == "Bolt"


def test_card_impact_of_a_deck_that_never_won_is_unclear() -> None:
    from app.stats.cards import CardRow
    from app.stats.core import wilson

    r = wilson(0, 6)
    row = CardRow("Beast Whisperer", 6, 0, r, wilson(0, 4), 0.0, 6, r, True)
    (x,) = card_impact([row], deck_rate=0.0)
    assert x["low"] == 0.0 and x["verdict"] == "unclear"


def test_usage_skips_a_two_faced_commander_by_its_front_face() -> None:
    """Forge names a transforming card by its front face; the deck lists "Front // Back"."""
    events = [
        {"type": "turn_start", "seat": 0},
        {"type": "draw", "from": "Library", "to": "Hand", "card": c("Liliana, Heretical Healer", 0, 1)},
        {"type": "draw", "from": "Library", "to": "Hand", "card": c("Sol Ring", 0, 2)},
    ]
    u = card_usage(events, commanders=[["Liliana, Heretical Healer // Liliana, Defiant Necromancer"]])
    assert u.drawn[0] == {"Sol Ring"}


def test_usage_counts_nonbasic_lands_but_not_basics() -> None:
    def draw(card: dict) -> dict:
        return {"type": "draw", "from": "Library", "to": "Hand", "card": card}

    def play(seat: int, card: dict) -> dict:
        return {"type": "land_played", "seat": seat, "card": card}

    events = [
        draw(c("Command Tower", 0, 1, land=True)),
        draw(c("Swamp", 0, 2, land=True)),
        draw(c("Snow-Covered Forest", 0, 3, land=True)),
        {"type": "turn_start", "seat": 0},
        play(0, c("Command Tower", 0, 1, land=True)),
        play(0, c("Swamp", 0, 2, land=True)),
        draw(c("Bojuka Bog", 0, 4, land=True)),  # drawn, never played
        # fetched straight onto the battlefield: neither drawn nor played
        {
            "type": "zone_change",
            "from": "Library",
            "to": "Battlefield",
            "card": c("Blood Crypt", 0, 5, land=True),
        },
        play(1, c("Reliquary Tower", 0, 6, land=True)),  # an opponent played it
    ]
    u = card_usage(events, commanders=[[], []])
    assert u.drawn == {0: {"Command Tower", "Bojuka Bog"}}
    assert u.cast == {0: {"Command Tower"}}


def test_usage_counts_two_faced_lands_by_the_name_they_were_drawn_by() -> None:
    """The log names a card played as its back face by that face."""
    events = [
        {"type": "turn_start", "seat": 0},
        {"type": "draw", "from": "Library", "to": "Hand", "card": c("Branchloft Pathway", 0, 1, land=True)},
        {"type": "draw", "from": "Library", "to": "Hand", "card": c("Boggart Trawler", 0, 2)},
        {"type": "land_played", "seat": 0, "card": c("Boulderloft Pathway", 0, 1, land=True)},
        {"type": "land_played", "seat": 0, "card": c("Boggart Bog", 0, 2, land=True)},
    ]
    u = card_usage(events)
    assert u.drawn == {0: {"Branchloft Pathway", "Boggart Trawler"}}
    assert u.cast == {0: {"Branchloft Pathway"}}
