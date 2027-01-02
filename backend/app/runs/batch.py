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
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any

from app.decks.parser import ParsedDeck
from app.engine.bridge import BridgeError, BridgePool
from app.runs.benchmark import deck_plans
from app.runs.rules import Rules
from app.runs.seats import endless_seat_orders, game_seed, seat_orders
from app.stats.blunders import GameBlunders, detect
from app.stats.cards import CardUsage, card_usage

# Bump on every AI change (profile, patch, bridge decision code). Reports compare same-version runs.
AI_VERSION = "forge-default-35"

# how often a running batch checks whether its run was cancelled
STOP_POLL_S = 2.0

# a run with a time limit gives up when this many games have failed and none has finished (a broken engine)
GIVE_UP_AFTER = 20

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
    games: int | None,
    seed: int,
    out_dir: Path,
    ai_profile: str = "",
    progress: Callable[[int, int | None, GameRecord], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
    skip: Collection[int] = (),
    ai_flat_mc: bool = False,
    flat_mc_one_seat: bool = False,
    time_limit_s: float | None = None,
) -> BatchResult:
    """Play the games. ``should_stop`` is checked after each game and every couple of seconds while games
    play; when it returns True the batch stops at once (games in progress are killed and not saved, so a
    resumed run plays them again; the rest are skipped) and ``BatchResult.stopped`` is set. It's called
    from a second thread, so it mustn't share a database session with ``progress``.

    ``ai_flat_mc`` turns on Forge's Monte Carlo look-ahead (slower); the run's ai_version gets "+mc".
    ``flat_mc_one_seat`` turns it on for one deck per game instead (deck ``i % players`` in game ``i``), to
    measure whether it wins more; the ai_version gets "+mc1".

    ``skip`` lists game indices already played (a resumed run). Seeds and seats depend only on the run
    seed and the index, so the remaining games are the same as if the run had never stopped.

    ``games=None`` with ``time_limit_s`` plays as many games as fit in that time: no game starts once the
    time is up, and the ones being played finish and count (dropping them would leave out the longest
    games and skew the stats)."""
    if (games is None) == (time_limit_s is None):
        raise ValueError("give either a number of games or a time limit")
    players = len(decks)
    seat_note = seat_orders(players, games).note if games is not None else None
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "games").mkdir(exist_ok=True)
    bridge_decks = [d.to_bridge() for d in decks]
    (out_dir / "run.json").write_text(
        json.dumps(
            {
                "format": "4p" if players == 4 else "1v1",
                "games": games,
                "time_limit_s": time_limit_s,
                "seed": seed,
                "rules": rules.to_json(),
                "decks": bridge_decks,
                "ai_version": ai_version(ai_flat_mc, flat_mc_one_seat),
                "ai_profile": ai_profile,
                "engine_version": pool.engine_version,
                "seat_note": seat_note,
            },
            indent=2,
        )
    )

    start = time.monotonic()
    stop = threading.Event()
    gave_up = threading.Event()

    def requests() -> Iterator[dict[str, Any]]:
        """The games still to play. The pool asks for one when an engine is free to play it."""
        for i, order in enumerate(endless_seat_orders(players)):
            if games is not None and i >= games:
                return
            if i in skip:
                continue
            if time_limit_s is not None and (
                time.monotonic() - start >= time_limit_s or stop.is_set() or gave_up.is_set()
            ):
                return
            yield {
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

    to_play = None if games is None else games - sum(1 for i in skip if i < games)

    logs: dict[str, list[dict[str, Any]]] = {}
    live: dict[str, LiveSink] = {}
    # live logs left by an earlier attempt (the app was killed mid-run) would show as games being played
    games_dir = out_dir / "games"
    for stale in (
        [*games_dir.glob("*.live.jsonl"), *games_dir.glob("*.ended.jsonl")] if games_dir.is_dir() else []
    ):
        remove_file(stale)

    def sink_for(req: dict[str, Any]) -> LiveSink:
        buf: list[dict[str, Any]] = []
        logs[req["game_id"]] = buf
        # The game's events as they happen, for spectators (api/live.py). Replaced by the .gz log at the end.
        sink = LiveSink(live_path(out_dir, int(req["game_id"])), req["seat_order"], buf)
        live[req["game_id"]] = sink
        return sink

    result = BatchResult(out_dir, seat_note=seat_note, engine_version=pool.engine_version)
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
    any_finished = bool(skip)
    try:
        with (out_dir / "results.jsonl").open("a" if skip else "w") as results_file:
            for done, (req, res) in enumerate(pool.map_games(requests(), sink_for), start=1):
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
                    lf.finished()
                    remove_file(lf.ended)
                remove_file(live_path(out_dir, idx))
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
                any_finished = any_finished or rec.result is not None
                if not any_finished and len(result.records) >= GIVE_UP_AFTER:
                    gave_up.set()
                if progress:
                    progress(done + len(skip), games, rec)
                if should_stop is not None and done != to_play and should_stop():
                    result.stopped = True
                    break
    finally:
        finished.set()
        # games a stopped run left running, or a crash: nobody will finish their live logs
        for gid, lf in live.items():
            lf.finished()
            remove_file(lf.ended)
            remove_file(live_path(out_dir, int(gid)))
    result.records.sort(key=lambda r: r.index)  # the pool yields games as they finish
    if games is None and (played := len(result.records) + len(skip)):
        result.seat_note = seat_orders(players, played).note
    result.wall_seconds = time.monotonic() - start
    return result


def ai_version(flat_mc: bool = False, one_seat: bool = False) -> str:
    return AI_VERSION + ("+mc" if flat_mc else "+mc1" if one_seat else "")


def uses_flat_mc(version: str) -> bool:
    """Whether a run with this ai_version had Forge's look-ahead on (the run table keeps only the version)."""
    return version.endswith("+mc")


class LiveSink:
    """Writes a game's events to its live log as they happen (``NNNN.live.jsonl``, which the pages count
    as a game being played). When the game ends, ``finished`` renames it to ``NNNN.ended.jsonl``, so
    spectators can still read it until the game is saved, but it no longer counts as playing."""

    def __init__(self, path: Path, seat_order: list[int], buf: list[dict[str, Any]]):
        self.path = path
        self.ended = ended_path(path)
        self.buf = buf
        self._lock = threading.Lock()
        self._f: IO[str] | None = path.open("w", encoding="utf-8")
        self._f.write(json.dumps({"type": "game_info", "seat_order": seat_order}) + "\n")
        self._f.flush()

    def __call__(self, ev: dict[str, Any]) -> None:
        self.buf.append(ev)
        with self._lock:
            if self._f is not None:
                self._f.write(json.dumps(ev, separators=(",", ":")) + "\n")
                self._f.flush()

    def finished(self) -> None:
        with self._lock:
            if self._f is None:
                return
            self._f.close()
            self._f = None
        for attempt in range(5):
            try:
                self.path.replace(self.ended)
                return
            except FileNotFoundError:
                return
            except OSError:  # Windows: open in a reader for a moment
                time.sleep(0.1 * (attempt + 1))


def remove_file(path: Path, tries: int = 5) -> None:
    """Delete a file, retrying briefly. On Windows a file that something else has open (the live page
    reading it, a virus scanner) can't be deleted for a moment; that must not fail the run."""
    for attempt in range(tries):
        try:
            path.unlink(missing_ok=True)
            return
        except OSError:
            if attempt == tries - 1:
                log.warning("couldn't delete %s", path, exc_info=True)
                return
            time.sleep(0.1 * (attempt + 1))


def live_path(out_dir: Path, index: int) -> Path:
    """Where a game in progress streams its events (raw: hands included, so server-side only)."""
    return out_dir / "games" / f"{index:04d}.live.jsonl"


def ended_path(live: Path) -> Path:
    """Where a finished game's live log waits until the game is saved."""
    return live.with_name(live.name.replace(".live.jsonl", ".ended.jsonl"))


def read_log(path: Path) -> list[dict[str, Any]]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return [json.loads(line) for line in f]
