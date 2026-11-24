import json
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

from app.decks.parser import parse_decklist
from app.runs.batch import read_log, run_batch
from app.runs.rules import preset


class FakePool:
    """Stands in for BridgePool: seat 0 always wins on round 5."""

    engine_version = "fake"

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []

    def map_games(
        self, requests: Iterable[dict[str, Any]], on_event: Callable[[dict[str, Any]], Any] | None = None
    ) -> Iterator[tuple[dict, dict]]:
        for req in requests:
            self.requests.append(req)
            sink = on_event(req) if on_event else None
            n = len(req["seat_order"])
            if sink:
                sink({"type": "turn_start", "seat": 0, "turn": 1})
                sink({"type": "game_end", "turn": 5})
            players = [
                {
                    "seat": s,
                    "slot": req["seat_order"][s],
                    "won": s == 0,
                    "mulligans": 0,
                    "final_life": 1,
                    **(
                        {}
                        if s == 0
                        else {
                            "elimination_order": s,
                            "elimination_round": 5,
                            "elimination_cause": "LifeReachedZero",
                            "last_loss_combat": True,
                        }
                    ),
                }
                for s in range(n)
            ]
            yield (
                req,
                {
                    "type": "result",
                    "game_id": req["game_id"],
                    "seed": req["seed"],
                    "end_reason": "win",
                    "winner_seat": 0,
                    "winner_slot": req["seat_order"][0],
                    "win_round": 5,
                    "rounds": 5,
                    "duration_ms": 10,
                    "players": players,
                },
            )


def decks(n: int) -> list:
    return [parse_decklist(f"Commander\n1 Cmdr {i}\nDeck\n99 Forest\n", name=f"D{i}") for i in range(n)]


def test_batch_writes_reproducible_run(tmp_path: Path) -> None:
    pool = FakePool()
    res = run_batch(pool, decks(4), preset("standard", "4p"), 8, 42, tmp_path)  # type: ignore[arg-type]
    assert len(res.finished) == 8
    run = json.loads((tmp_path / "run.json").read_text())
    assert run["seed"] == 42 and run["rules"]["starting_life"] == 40 and run["engine_version"] == "fake"
    assert len((tmp_path / "results.jsonl").read_text().splitlines()) == 8
    assert read_log(tmp_path / "games" / "0000.jsonl.gz")[0]["type"] == "turn_start"
    # seats rotate: every deck starts twice in 8 games
    firsts = sorted(r["seat_order"][0] for r in pool.requests)
    assert firsts == [0, 0, 1, 1, 2, 2, 3, 3]
    # same run seed -> same game seeds
    pool2 = FakePool()
    run_batch(pool2, decks(4), preset("standard", "4p"), 8, 42, tmp_path / "again")  # type: ignore[arg-type]
    assert [r["seed"] for r in pool.requests] == [r["seed"] for r in pool2.requests]
    assert pool.requests[0]["rules"] == {
        "starting_life": 40,
        "commander_damage": 21,
        "first_mulligan_free": True,
        "turn_cap": 25,
        "ai_flat_mc": False,
    }
