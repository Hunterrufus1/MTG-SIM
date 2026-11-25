"""Run a batch of AI games and keep everything needed to reproduce and report it.

Output folder layout:
    run.json              decks, rules, seed, engine and AI versions, seat note
    results.jsonl         one bridge result per game (plus index and seat_order)
    games/NNNN.jsonl.gz   full event log per game
    report.json           stats report (written by the CLI)
"""

from __future__ import annotations

import gzip
import json
import logging
import threading
import time
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any

from app.decks.parser import ParsedDeck
from app.engine.bridge import BridgeError, BridgePool
from app.runs.benchmark import deck_plans
from app.runs.rules import Rules
from app.runs.seats import game_seed, seat_orders
from app.stats.blunders import GameBlunders, detect
from app.stats.cards import CardUsage, card_usage

# Bump on every AI change (profile, patch, bridge decision code). Reports compare same-version runs.
AI_VERSION = "forge-default-4"

# how often a running batch checks whether its run was cancelled
STOP_POLL_S = 2.0

log = logging.getLogger(__name__)


@dataclass
class GameRecord:
    index: int
    seed: int
    seat_order: list[int]
    result: dict[str, Any] | None
    error: str | None
    log_path: Path | None
    blunders: GameBlunders | None = None
    cards: CardUsage | None = None
    plans: dict[int, dict[str, Any]] = field(default_factory=dict)  # seat -> Forge's read of the deck


@dataclass
class BatchResult:
    out_dir: Path
    records: list[GameRecord] = field(default_factory=list)
    seat_note: str | None = None
    engine_version: str = ""
    wall_seconds: float = 0.0
    stopped: bool = False

    @property
    def finished(self) -> list[GameRecord]:
        return [r for r in self.records if r.result is not None]


def run_batch(
    pool: BridgePool,
    decks: Sequence[ParsedDeck],
    rules: Rules,
    games: int,
    seed: int,
    out_dir: Path,
    ai_profile: str = "",
    progress: Callable[[int, int, GameRecord], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
    skip: Collection[int] = (),
    ai_flat_mc: bool = False,
    flat_mc_one_seat: bool = False,
) -> BatchResult:
    """Play the games. ``should_stop`` is checked after each game and every couple of seconds while games
    play; when it returns True the batch stops at once (games in progress are killed and not saved, so a
    resumed run plays them again; the rest are skipped) and ``BatchResult.stopped`` is set. It's called
    from a second thread, so it mustn't share a database session with ``progress``.

    ``ai_flat_mc`` turns on Forge's Monte Carlo look-ahead (slower); the run's ai_version gets "+mc".
    ``flat_mc_one_seat`` turns it on for one deck per game instead (deck ``i % players`` in game ``i``), to
    measure whether it wins more; the ai_version gets "+mc1".

    ``skip`` lists game indices already played (a resumed run). Seeds and seats depend only on the run
    seed and the index, so the remaining games are the same as if the run had never stopped."""
    players = len(decks)
    plan = seat_orders(players, games)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "games").mkdir(exist_ok=True)
    bridge_decks = [d.to_bridge() for d in decks]
    (out_dir / "run.json").write_text(
        json.dumps(
            {
                "format": "4p" if players == 4 else "1v1",
                "games": games,
                "seed": seed,
                "rules": rules.to_json(),
                "decks": bridge_decks,
                "ai_version": ai_version(ai_flat_mc, flat_mc_one_seat),
                "ai_profile": ai_profile,
                "engine_version": pool.engine_version,
                "seat_note": plan.note,
            },
            indent=2,
        )
    )

    requests = []
    for i, order in enumerate(plan.orders):
        if i in skip:
            continue
        requests.append(
            {
                "game_id": f"{i:04d}",
                "decks": bridge_decks,
                "seat_order": order,
                "rules": {
                    **rules.to_bridge(),
                    "ai_flat_mc": ai_flat_mc,
                    **({"ai_flat_mc_slots": [i % players]} if flat_mc_one_seat else {}),
                },
                "seed": game_seed(seed, i),
                "ai_profile": [ai_profile] * players,
            }
        )

    logs: dict[str, list[dict[str, Any]]] = {}
    live: dict[str, IO[str]] = {}

    def sink_for(req: dict[str, Any]) -> Callable[[dict[str, Any]], None]:
        buf: list[dict[str, Any]] = []
        logs[req["game_id"]] = buf
        # The game's events as they happen, for spectators (api/live.py). Replaced by the .gz log at the end.
        f = live_path(out_dir, int(req["game_id"])).open("w", encoding="utf-8")
        live[req["game_id"]] = f
        f.write(json.dumps({"type": "game_info", "seat_order": req["seat_order"]}) + "\n")
        f.flush()

        def sink(ev: dict[str, Any]) -> None:
            buf.append(ev)
            f.write(json.dumps(ev, separators=(",", ":")) + "\n")
            f.flush()

        return sink

    result = BatchResult(out_dir, seat_note=plan.note, engine_version=pool.engine_version)
    start = time.monotonic()
    stop = threading.Event()
    finished = threading.Event()

    def watch() -> None:
        # a cancel stops the games in progress instead of waiting for them (up to max_seconds each)
        while not finished.wait(STOP_POLL_S):
            try:
                wanted = should_stop is not None and should_stop()
            except Exception:  # a database hiccup shouldn't kill the watcher; the next poll retries
                log.exception("checking whether to stop failed")
                continue
            if wanted:
                stop.set()
                pool.abort()
                return

    watcher = threading.Thread(target=watch, name="batch stop watcher", daemon=True)
    if should_stop is not None:
        watcher.start()
    try:
        with (out_dir / "results.jsonl").open("a" if skip else "w") as results_file:
            for done, (req, res) in enumerate(pool.map_games(requests, sink_for), start=1):
                if stop.is_set():
                    # cancelled: this game was killed (or finished in the same moment); don't save it
                    result.stopped = True
                    break
                gid = req["game_id"]
                events = logs.pop(gid, [])
                idx = int(gid)
                log_path = out_dir / "games" / f"{gid}.jsonl.gz"
                with gzip.open(log_path, "wt", encoding="utf-8") as f:
                    for ev in events:
                        f.write(json.dumps(ev, separators=(",", ":")) + "\n")
                lf = live.pop(gid, None)
                if lf is not None:
                    lf.close()
                live_path(out_dir, idx).unlink(missing_ok=True)
                if isinstance(res, BridgeError):
                    rec = GameRecord(idx, req["seed"], req["seat_order"], None, str(res), log_path)
                else:
                    res = {**res, "index": idx, "seat_order": req["seat_order"]}
                    results_file.write(json.dumps(res) + "\n")
                    results_file.flush()
                    commanders = [decks[slot].commanders for slot in req["seat_order"]]
                    rec = GameRecord(
                        idx,
                        req["seed"],
                        req["seat_order"],
                        res,
                        None,
                        log_path,
                        detect(events),
                        card_usage(events, commanders),
                        deck_plans(events),
                    )
                result.records.append(rec)
                if progress:
                    progress(done + len(skip), games, rec)
                if should_stop is not None and done < len(requests) and should_stop():
                    result.stopped = True
                    break
    finally:
        finished.set()
        # games a stopped run left running, or a crash: nobody will finish their live logs
        for gid, lf in live.items():
            lf.close()
            live_path(out_dir, int(gid)).unlink(missing_ok=True)
    result.records.sort(key=lambda r: r.index)  # the pool yields games as they finish
    result.wall_seconds = time.monotonic() - start
    return result


def ai_version(flat_mc: bool = False, one_seat: bool = False) -> str:
    return AI_VERSION + ("+mc" if flat_mc else "+mc1" if one_seat else "")


def uses_flat_mc(version: str) -> bool:
    """Whether a run with this ai_version had Forge's look-ahead on (the run table keeps only the version)."""
    return version.endswith("+mc")


def live_path(out_dir: Path, index: int) -> Path:
    """Where a game in progress streams its events (raw: hands included, so server-side only)."""
    return out_dir / "games" / f"{index:04d}.live.jsonl"


def read_log(path: Path) -> list[dict[str, Any]]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return [json.loads(line) for line in f]
