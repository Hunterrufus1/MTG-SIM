"""Spectating: a game streams its events while it plays, and spectators get final steps only."""

import json
from pathlib import Path
from typing import Any

from conftest import Env, GamePool
from test_api_runs import make_decks, play, start
from test_playlog import EVENTS, HIDDEN, NAMES

from app.runs.batch import live_path
from app.runs.replay import replay


def write_live(env: Env, run_id: int, index: int, events: list[dict[str, Any]]) -> Path:
    path = live_path(env.cfg.storage_dir / "runs" / str(run_id), index)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"type": "game_info", "seat_order": [0, 1]})] + [json.dumps(e) for e in events]
    path.write_text("\n".join(lines) + "\n" + '{"type": "half-writ')  # the engine is mid-line
    return path


def test_unfinished_game_only_sends_final_steps() -> None:
    full = replay(EVENTS, NAMES, [[], []])["steps"]
    for cut in range(1, len(EVENTS)):
        part = replay(EVENTS[:cut], NAMES, [[], []], complete=False)["steps"]
        assert part == full[: len(part)], f"step changed after {cut} events"
    assert len(replay(EVENTS[:12], NAMES, [[], []], complete=False)["steps"]) < len(full)


def test_spectate_run_plays_one_game_and_cleans_up(env: Env) -> None:
    c = env.sign_in()
    decks = make_decks(c, 2)
    assert start(c, decks, games=10, mode="spectate").status_code == 422
    assert start(c, decks, games=10, mode="play").status_code == 422
    run = start(c, decks, games=1, mode="spectate").json()
    assert run["mode"] == "spectate"
    assert c.get(f"/runs/{run['id']}/live").json() == {
        "status": "queued",
        "games": 1,
        "games_done": 0,
        "playing": [],
    }
    assert play(env, run["id"]) == "finished"
    games = env.cfg.storage_dir / "runs" / str(run["id"]) / "games"
    assert not list(games.glob("*.live.jsonl")) and (games / "0000.jsonl.gz").is_file()
    done = c.get(f"/runs/{run['id']}/games/0/live?since=0").json()
    assert done["done"] is True and done["total"] == len(done["steps"]) > 0


def test_batch_streams_events_while_a_game_plays(env: Env) -> None:
    c = env.sign_in()
    run = start(c, make_decks(c, 2), games=10).json()
    seen: list[bool] = []

    class Watching(GamePool):
        def map_games(self, requests: Any, on_event: Any = None) -> Any:
            def sink_for(req: dict[str, Any]) -> Any:
                sink = on_event(req)
                path = live_path(env.cfg.storage_dir / "runs" / str(run["id"]), int(req["game_id"]))

                def check(ev: dict[str, Any]) -> None:
                    sink(ev)
                    lines = path.read_text().splitlines()
                    seen.append(json.loads(lines[0])["seat_order"] == req["seat_order"] and len(lines) >= 2)

                return check

            return super().map_games(requests, sink_for)

    assert play(env, run["id"], Watching()) == "finished"
    assert seen and all(seen)


def test_live_routes_follow_a_game_and_hide_hands(env: Env) -> None:
    c = env.sign_in()
    run = start(c, make_decks(c, 2), games=10).json()
    rid = run["id"]
    write_live(env, rid, 3, EVENTS[:20])
    assert c.get(f"/runs/{rid}/live").json()["playing"] == [3]

    first = c.get(f"/runs/{rid}/games/3/live").json()
    assert first["done"] is False and first["steps"] and first["seats"][1]["name"] == "D1"
    assert HIDDEN not in json.dumps(first)
    n = first["total"]
    write_live(env, rid, 3, EVENTS)
    more = c.get(f"/runs/{rid}/games/3/live?since={n}").json()
    assert more["since"] == n and more["total"] > n and len(more["steps"]) == more["total"] - n

    mine = c.get(f"/runs/{rid}/games/3/live?hands=true").json()
    assert HIDDEN in json.dumps(mine)
    token = c.post(f"/runs/{rid}/share").json()["token"]
    anon = env.new_client()
    shared = anon.get(f"/share/{token}/games/3/live?hands=true").json()
    assert HIDDEN not in json.dumps(shared) and shared["total"] == mine["total"]
    assert anon.get(f"/share/{token}/live").json()["playing"] == [3]

    waiting = c.get(f"/runs/{rid}/games/5/live").json()
    assert waiting["steps"] == [] and waiting["done"] is False
    assert c.get(f"/runs/{rid}/games/10/live").status_code == 404
    other = env.sign_in("other@example.com", env.new_client())
    assert other.get(f"/runs/{rid}/games/3/live").status_code == 404
    assert other.get(f"/runs/{rid}/live").status_code == 404


def test_activity_says_how_long_ago_a_game_acted(env: Env) -> None:
    import os
    import time

    c = env.sign_in()
    run = start(c, make_decks(c, 2), games=10).json()
    assert c.get(f"/runs/{run['id']}/activity").json() == {
        "status": "queued",
        "playing": 0,
        "seconds_since_action": None,
    }
    old = write_live(env, run["id"], 0, EVENTS[:3])
    os.utime(old, (time.time() - 60, time.time() - 60))
    got = c.get(f"/runs/{run['id']}/activity").json()
    assert got["playing"] == 1 and 59 <= got["seconds_since_action"] < 70
    write_live(env, run["id"], 1, EVENTS[:3])  # the newest game counts
    got = c.get(f"/runs/{run['id']}/activity").json()
    assert got["playing"] == 2 and got["seconds_since_action"] < 5
    other = env.sign_in("other@example.com", env.new_client())
    assert other.get(f"/runs/{run['id']}/activity").status_code == 404
