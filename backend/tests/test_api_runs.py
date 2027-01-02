from typing import Any

import pytest
from conftest import DECK_TEXT, Env, GamePool
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.models import CardGameStat, Game, Run, User
from app.workers.jobs import execute_run


def make_decks(c: TestClient, n: int = 4) -> list[int]:
    return [
        c.post("/decks", json={"text": DECK_TEXT.format(i=i), "name": f"D{i}"}).json()["id"] for i in range(n)
    ]


def start(c: TestClient, ids: list[int], games: int = 10, **extra: Any) -> Any:
    return c.post("/runs", json={"deck_ids": ids, "game_count": games, **extra})


def play(env: Env, run_id: int, pool: GamePool | None = None) -> str:
    return execute_run(run_id, env.sessions, pool or GamePool(), env.cfg)


def test_presets(env: Env) -> None:
    p = env.client.get("/rules/presets").json()
    assert p["presets"]["standard"]["4p"]["starting_life"] == 40
    assert p["presets"]["standard"]["4p"]["first_mulligan_free"] is True
    assert p["presets"]["standard"]["1v1"]["first_mulligan_free"] is False
    assert p["presets"]["duel"]["1v1"]["starting_life"] == 20
    assert p["run_sizes"] == [10, 100, 1000]


def test_start_run_checks_input(env: Env) -> None:
    c = env.sign_in()
    ids = make_decks(c)
    assert start(c, ids[:3]).status_code == 422
    for games in (0, -5, 100_001, None):
        assert start(c, ids, games=games).status_code == 422, games
    assert start(c, ids, mode="play").status_code == 422
    r = start(c, ids, rules={"preset": "custom", "turn_cap": 1})
    assert r.status_code == 422
    assert env.queued == []


def test_run_end_to_end(env: Env) -> None:
    c = env.sign_in()
    ids = make_decks(c)
    r = start(c, ids, games=10, seed=7, rules={"preset": "standard", "starting_life": 30})
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["status"] == "queued" and run["format"] == "4p" and run["rules"]["preset"] == "custom"
    assert run["rules"]["starting_life"] == 30 and run["notify"] is False
    assert env.queued == [run["id"]]
    assert c.get(f"/runs/{run['id']}").json()["queue_position"] == 0

    assert play(env, run["id"], GamePool(winner_seat=0)) == "finished"
    got = c.get(f"/runs/{run['id']}").json()
    assert got["status"] == "finished" and got["games_done"] == 10 and got["engine_version"] == "fake-engine"

    rep = c.get(f"/runs/{run['id']}/stats").json()["stats"]
    assert rep["games"] == 10 and rep["rough"] is True and rep["partial"] is False
    # seat 0 always wins, and seats rotate, so wins split 3/3/2/2 (10 games over 4 seats)
    assert sorted(w["successes"] for w in rep["win_rate"]) == [2, 2, 3, 3]
    assert rep["seat_note"]
    for w in rep["win_rate"]:
        assert 0 <= w["low"] <= w["rate"] <= w["high"] <= 1
    assert "card_win_rate" in rep and "significance" not in rep

    games = c.get(f"/runs/{run['id']}/games").json()
    assert games["total"] == 10 and len(games["games"]) == 10
    assert "result" not in games["games"][0]  # no raw results or logs to the client
    with env.sessions() as s:
        assert s.scalar(select(func.count()).select_from(CardGameStat)) == 4


def test_partial_stats_while_running(env: Env) -> None:
    c = env.sign_in()
    run = start(c, make_decks(c), games=10).json()
    seen: list[dict[str, Any]] = []

    def peek(n: int) -> None:
        if n == 5:
            seen.append(c.get(f"/runs/{run['id']}/stats").json())

    play(env, run["id"], GamePool(on_game=peek))
    # the 5th game is saved after the pool yields it, so the peek sees 4
    assert seen[0]["run"]["status"] == "running"
    assert seen[0]["stats"]["partial"] is True and seen[0]["stats"]["games"] == 4


def test_cancel_queued_and_running(env: Env) -> None:
    c = env.sign_in()
    ids = make_decks(c)
    queued = start(c, ids).json()
    assert c.post(f"/runs/{queued['id']}/cancel").json()["status"] == "cancelled"
    assert play(env, queued["id"]) == "cancelled"

    running = start(c, ids, games=100).json()

    def cancel_at(n: int) -> None:
        if n == 3:
            assert c.post(f"/runs/{running['id']}/cancel").json()["status"] == "cancelling"

    assert play(env, running["id"], GamePool(on_game=cancel_at)) == "cancelled"
    got = c.get(f"/runs/{running['id']}").json()
    assert got["status"] == "cancelled" and got["games_done"] < 100
    assert c.post(f"/runs/{running['id']}/cancel").status_code == 200
    assert c.delete(f"/runs/{running['id']}").status_code == 204


def test_no_deep_run_limit(env: Env) -> None:
    c = env.sign_in()
    ids = make_decks(c, 2)
    for _ in range(4):
        first = start(c, ids, games=1000)
        assert first.status_code == 201 and first.json()["notify"] is True and first.json()["format"] == "1v1"
    assert play(env, first.json()["id"]) == "finished"
    rep = c.get(f"/runs/{first.json()['id']}/stats").json()["stats"]
    assert "significance" in rep and "who_eliminates_whom" in rep and "card_impact" in rep


def give_to_someone_else(env: Env, run_id: int) -> None:
    with env.sessions() as s:
        other = User(email="someone-else", auth_provider="local")
        s.add(other)
        s.flush()
        r = s.get(Run, run_id)
        assert r is not None
        r.user_id = other.id
        s.commit()


def test_run_validation_blocks_unless_forced(env: Env) -> None:
    c = env.sign_in()
    ids = make_decks(c, 1) + [
        c.post("/decks", json={"text": "Commander\n1 X\nDeck\n10 Forest\n"}).json()["id"]
    ]
    r = start(c, ids)
    assert r.status_code == 422 and r.json()["detail"]["decks"][0]["slot"] == 1
    assert start(c, ids, force=True).status_code == 201


def test_other_users_runs_are_not_found(env: Env) -> None:
    c = env.sign_in()
    run = start(c, make_decks(c)).json()
    play(env, run["id"])
    give_to_someone_else(env, run["id"])
    assert c.get(f"/runs/{run['id']}").status_code == 404
    assert c.get(f"/runs/{run['id']}/stats").status_code == 404
    assert c.get("/runs").json() == []
    assert c.get("/share/anything").status_code == 404  # share links are gone with the hosted site


def test_failed_queue_marks_run_failed(env: Env) -> None:
    def broken(run_id: int) -> None:
        raise RuntimeError("queue stopped")

    env.app.state.enqueue = broken
    c = env.sign_in()
    r = start(c, make_decks(c))
    assert r.status_code == 503
    assert c.get("/runs").json()[0]["status"] == "failed"


def test_job_failure_is_recorded(env: Env) -> None:
    class Boom(GamePool):
        def map_games(self, requests: Any, on_event: Any = None) -> Any:
            raise RuntimeError("bridge exploded")
            yield

    c = env.sign_in()
    run = start(c, make_decks(c), notify=True).json()
    assert play(env, run["id"], Boom()) == "failed"
    got = c.get(f"/runs/{run['id']}").json()
    assert got["status"] == "failed" and "bridge exploded" in got["error"]
    with env.sessions() as s:
        assert s.scalar(select(func.count()).select_from(Game)) == 0
        r = s.get(Run, run["id"])
        assert r is not None and r.finished_at is not None


@pytest.mark.parametrize("missing", [999])
def test_missing_run(env: Env, missing: int) -> None:
    assert execute_run(missing, env.sessions, GamePool(), env.cfg) == "missing"


def test_unhandled_error_is_json(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    """An unexpected exception still answers with JSON, so the web app can show a readable message."""
    c = env.sign_in()
    run = start(c, make_decks(c), games=10).json()

    def boom(*_: Any) -> Any:
        raise RuntimeError("boom")

    monkeypatch.setattr("app.api.runs.run_stats", boom)
    raw = TestClient(env.app, base_url="http://api.test", raise_server_exceptions=False, cookies=c.cookies)
    r = raw.get(f"/runs/{run['id']}/stats")
    assert r.status_code == 500
    assert r.headers["content-type"].startswith("application/json")
    assert f"/runs/{run['id']}/stats" in r.json()["detail"]


def test_look_ahead_option_reaches_the_engine(env: Env) -> None:
    c = env.sign_in()
    ids = make_decks(c)
    plain = start(c, ids, games=10).json()
    assert plain["look_ahead"] is False and not plain["ai_version"].endswith("+mc")
    deep = start(c, ids, games=10, look_ahead=True).json()
    assert deep["look_ahead"] is True and deep["ai_version"].endswith("+mc")

    pool = GamePool()
    assert play(env, deep["id"], pool) == "finished"
    assert pool.requests and all(r["rules"]["ai_flat_mc"] is True for r in pool.requests)
    off = GamePool()
    assert play(env, plain["id"], off) == "finished"
    assert all(r["rules"]["ai_flat_mc"] is False for r in off.requests)
    assert c.get(f"/runs/{deep['id']}").json()["look_ahead"] is True


def test_archetype_override_reaches_forge_and_plans_are_kept(env: Env) -> None:
    c = env.sign_in()
    ids = make_decks(c)
    r = c.patch(f"/decks/{ids[0]}", json={"archetype": "control"})
    assert r.status_code == 200 and r.json()["archetype_override"] == "control"
    assert c.patch(f"/decks/{ids[0]}", json={"archetype": "tempo"}).status_code == 422
    assert c.get(f"/decks/{ids[0]}").json()["forge_plan"] is None  # no runs yet

    run = start(c, ids, games=10).json()
    assert [d["archetype_override"] for d in run["decks"]] == ["control", None, None, None]
    pool = GamePool()
    assert play(env, run["id"], pool) == "finished"
    assert all(r["decks"][0]["archetype"] == "control" for r in pool.requests)
    assert all("archetype" not in d for r in pool.requests for d in r["decks"][1:])

    decks = c.get(f"/runs/{run['id']}").json()["decks"]
    assert decks[0]["plan"]["archetype"] == "control" and decks[0]["plan"]["forced"] is True
    assert decks[1]["plan"] == {"archetype": "midrange", "strategies": [], "combos": [], "forced": False}
    # the deck page shows Forge's own read, so a forced run doesn't count
    assert c.get(f"/decks/{ids[0]}").json()["forge_plan"] is None
    assert c.get(f"/decks/{ids[1]}").json()["forge_plan"]["archetype"] == "midrange"

    # clearing the override: later runs let Forge choose again
    assert c.patch(f"/decks/{ids[0]}", json={"archetype": ""}).json()["archetype_override"] is None
    assert start(c, ids, games=10).json()["decks"][0]["archetype_override"] is None


def test_deck_hints_are_saved_and_reach_the_engine(env: Env) -> None:
    c = env.sign_in()
    ids = make_decks(c)
    deck = c.get(f"/decks/{ids[0]}").json()
    card = deck["cards"][0]["name"]
    assert deck["hints"] == {"themes": [], "cards": {}, "combos": []}

    bad = [
        {"themes": ["tempo"]},
        {"themes": ["tokens", "counters", "storm"]},
        {"cards": {card: ["protect"]}},
        {"cards": {"Not In This Deck": ["key"]}},
    ]
    for hints in bad:
        assert c.patch(f"/decks/{ids[0]}", json={"hints": hints}).status_code == 422, hints

    blink = {"themes": ["blink"], "cards": {card: ["blink"]}, "combos": []}
    assert c.patch(f"/decks/{ids[0]}", json={"hints": blink}).json()["hints"] == blink
    no_blink = {"themes": ["blink"], "cards": {card: ["no_blink"]}, "combos": []}
    assert c.patch(f"/decks/{ids[0]}", json={"hints": no_blink}).json()["hints"] == no_blink
    tutor = {"themes": [], "cards": {card: ["tutor"]}, "combos": []}
    assert c.patch(f"/decks/{ids[0]}", json={"hints": tutor}).json()["hints"] == tutor
    for pair in (["blink", "no_blink"], ["donate", "no_donate"]):
        both = {"cards": {card: pair}}
        assert c.patch(f"/decks/{ids[0]}", json={"hints": both}).status_code == 422
    for tag in ("donate", "no_donate"):
        donate = {"themes": ["donate"], "cards": {card: [tag]}, "combos": []}
        assert c.patch(f"/decks/{ids[0]}", json={"hints": donate}).json()["hints"] == donate

    hints = {
        "themes": ["tokens", "lifegain"],
        "cards": {card: ["key", "cast_early", "key"], deck["commanders"][0]: []},
    }
    got = c.patch(f"/decks/{ids[0]}", json={"hints": hints, "archetype": "aggro"}).json()
    assert got["hints"] == {
        "themes": ["tokens", "lifegain"],
        "cards": {card: ["cast_early", "key"]},
        "combos": [],
    }
    assert got["archetype_override"] == "aggro"

    run = start(c, ids, games=10).json()
    assert run["uses_hints"] is True
    assert run["decks"][0]["hints"] == got["hints"] and run["decks"][1]["hints"] is None
    pool = GamePool()
    assert play(env, run["id"], pool) == "finished"
    sent = [r["decks"][0] for r in pool.requests]
    assert all(d["hints"] == got["hints"] for d in sent)
    assert all("hints" not in r["decks"][1] for r in pool.requests)

    # editing the deck's hints later doesn't change the run that already used them
    c.patch(f"/decks/{ids[0]}", json={"hints": {"themes": [], "cards": {}}, "archetype": ""})
    assert c.get(f"/decks/{ids[0]}").json()["hints"] == {"themes": [], "cards": {}, "combos": []}
    assert c.get(f"/runs/{run['id']}").json()["decks"][0]["hints"] == got["hints"]
    assert start(c, ids, games=10).json()["uses_hints"] is False


def test_deck_combos_are_saved_and_reach_the_engine(env: Env) -> None:
    c = env.sign_in()
    ids = make_decks(c)
    more = [f"Card {i}" for i in range(1, 9)]
    text = "Commander\n1 Cmdr 0\nDeck\n1 Card A\n1 Card B\n1 Card D\n" + "".join(f"1 {n}\n" for n in more)
    c.patch(f"/decks/{ids[0]}", json={"text": text + "88 Forest\n"})
    a, b, d, cmdr = "Card A", "Card B", "Card D", "Cmdr 0"

    bad = [
        [[a]],  # one card is no combo
        [[a, b, d, cmdr, *more]],  # eleven is past the cap
        [[a, a]],  # the same card twice is one card
        [[a, "Not In This Deck"]],
        [[a, b]] * 21,  # too many
    ]
    for combos in bad:
        r = c.patch(f"/decks/{ids[0]}", json={"hints": {"combos": combos}})
        assert r.status_code == 422, combos

    # a combo of four cards, or of ten, is fine too
    four, ten = [a, b, d, cmdr], [a, b, *more]
    got = c.patch(f"/decks/{ids[0]}", json={"hints": {"combos": [four, ten]}})
    assert got.status_code == 200, got.text
    assert got.json()["hints"]["combos"] == [four, ten]

    combos = [[cmdr, a], [a, b, d], [b, a, d], [f" {a} ", cmdr]]
    got = c.patch(f"/decks/{ids[0]}", json={"hints": {"combos": combos}}).json()
    # the same combo in another order, or with spaces, is saved once
    assert got["hints"] == {"themes": [], "cards": {}, "combos": [[cmdr, a], [a, b, d]]}

    # combos alone are hints: the run uses them and the engine gets them
    run = start(c, ids, games=10).json()
    assert run["uses_hints"] is True
    assert run["decks"][0]["hints"]["combos"] == [[cmdr, a], [a, b, d]]
    pool = GamePool()
    assert play(env, run["id"], pool) == "finished"
    assert all(r["decks"][0]["hints"]["combos"] == [[cmdr, a], [a, b, d]] for r in pool.requests)

    # saving themes and tags without combos clears them, as for the other hints
    got = c.patch(f"/decks/{ids[0]}", json={"hints": {"themes": ["tokens"]}}).json()
    assert got["hints"]["combos"] == []


def test_delete_run_and_deck_with_runs(env: Env) -> None:
    c = env.sign_in()
    ids = make_decks(c)
    run = start(c, ids, games=10, seed=3).json()
    assert c.delete(f"/runs/{run['id']}").status_code == 409  # still queued
    assert play(env, run["id"]) == "finished"
    folder = env.cfg.storage_dir / "runs" / str(run["id"])
    assert folder.is_dir()

    # a deck with runs leaves the deck list, and the run's report still has it
    assert c.delete(f"/decks/{ids[0]}").status_code == 204
    assert ids[0] not in [d["id"] for d in c.get("/decks").json()]
    assert c.get(f"/decks/{ids[0]}").status_code == 404
    assert c.delete(f"/decks/{ids[0]}").status_code == 404
    assert start(c, ids).status_code == 404
    assert c.get(f"/runs/{run['id']}").json()["decks"][0]["name"] == "D0"
    assert c.get(f"/runs/{run['id']}/stats").status_code == 200

    # the owner deletes the run, and its saved games go too
    assert c.delete(f"/runs/{run['id']}").status_code == 204
    assert c.get(f"/runs/{run['id']}").status_code == 404
    assert run["id"] not in [r["id"] for r in c.get("/runs").json()]
    assert not folder.exists()
    with env.sessions() as db:
        assert db.scalar(select(func.count()).select_from(Game).where(Game.run_id == run["id"])) == 0


def test_games_per_hour_counts_finished_games_over_the_run_so_far() -> None:
    from datetime import UTC, datetime, timedelta

    from app.api.runs import games_per_hour
    from app.models import Run

    start = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    run = Run(started_at=start, games_done=50)
    assert games_per_hour(run, now=start + timedelta(minutes=30)) == 100.0
    run.finished_at = start + timedelta(hours=2)
    assert games_per_hour(run, now=start + timedelta(hours=5)) == 25.0  # a finished run stops at its end
    run.started_at = start.replace(tzinfo=None)  # SQLite hands back naive UTC times
    assert games_per_hour(run) == 25.0
    assert games_per_hour(Run(started_at=start, games_done=0), now=start + timedelta(hours=1)) is None
    assert games_per_hour(Run(started_at=start, games_done=3), now=start + timedelta(seconds=30)) is None
    assert games_per_hour(Run(started_at=None, games_done=3)) is None
