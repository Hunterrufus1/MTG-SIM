"""Client for the Java engine bridge (JSON lines over stdin/stdout).

One ``Bridge`` is one warm JVM with Forge's card database loaded. ``BridgePool`` keeps several and
plays games on them in parallel. A bridge that dies or reports a stuck game is restarted.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import subprocess
import sys
import threading
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

Json = dict[str, Any]
log = logging.getLogger(__name__)
EventSink = Callable[[Json], None]


class BridgeError(RuntimeError):
    """The bridge rejected a request (bad deck, bad rules) or failed while running it."""


class BadRequest(BridgeError):
    """The request itself is wrong (an unknown card, bad rules): the same game would fail on any engine."""


class GameHung(BridgeError):
    """The game never finished and its engine was killed at the deadline."""


# Java's throughput collector: a game is one busy thread with short-lived garbage, and the parallel
# collector used 8% less CPU than the default G1 on the benchmark pod (docs/forge-notes.md). One GC thread
# and two JIT compiler threads per engine: by default every engine starts one of each per core, so a dozen
# engines fight over the CPU (12% faster runs with these, games unchanged). MTGSIM_JAVA_OPTS replaces these.
DEFAULT_JAVA_OPTS = ("-Xmx3g", "-XX:+UseParallelGC", "-XX:ParallelGCThreads=1", "-XX:CICompilerCount=2")


@dataclass(frozen=True)
class BridgeConfig:
    jar: Path
    forge_assets: Path
    java: str = "java"
    java_opts: tuple[str, ...] = DEFAULT_JAVA_OPTS

    @classmethod
    def from_env(cls) -> BridgeConfig:
        jar = os.environ.get("MTGSIM_BRIDGE_JAR")
        assets = os.environ.get("MTGSIM_FORGE_ASSETS")
        if not jar or not assets:
            raise BridgeError("set MTGSIM_BRIDGE_JAR and MTGSIM_FORGE_ASSETS (see CLAUDE.md)")
        env_opts = os.environ.get("MTGSIM_JAVA_OPTS")
        opts = tuple(env_opts.split()) if env_opts else DEFAULT_JAVA_OPTS
        return cls(Path(jar), Path(assets), os.environ.get("MTGSIM_JAVA", "java"), opts)


# Always passed to Java, whatever MTGSIM_JAVA_OPTS says. Java prints its own warnings (low memory, a full
# code cache) to stdout, where they would break the protocol, so they go to stderr; and Windows' default
# file encoding is not UTF-8, which card names with accents need.
FIXED_JAVA_OPTS = ("-XX:+DisplayVMOutputToStderr", "-Dfile.encoding=UTF-8")


_NOISE = ("was not assigned to any set", "dated in the future", "Read cards:")


def stderr_tail(path: Path | None, lines: int = 5, limit: int = 600) -> str:
    """The last few meaningful lines of a bridge's stderr log (Forge's card-loading chatter left out)."""
    if path is None or not path.exists():
        return ""
    with path.open("rb") as f:
        f.seek(max(0, f.seek(0, 2) - 64_000))
        text = f.read().decode("utf-8", "replace")
    kept = [ln.strip() for ln in text.splitlines() if ln.strip() and not any(n in ln for n in _NOISE)]
    return " | ".join(kept[-lines:])[-limit:]


DEFAULT_MAX_SECONDS = 600  # RulesConfig.maxSeconds in the bridge
# The bridge counts max_seconds in CPU time and stops a game by the wall clock at this many times it
# (GameRunner.WALL_BACKSTOP), so a busy computer doesn't turn slow games into draws.
WALL_BACKSTOP = 3
STOPPED = "stopped"  # the start of the error for a game killed because its run was cancelled
WATCHDOG_GRACE_S = 90  # on top of the bridge's wall-clock limit: its own 30 s guard, plus a minute to spare


def game_deadline(request: Json) -> float:
    """How long a run_game request may take before the client gives up on the JVM."""
    rules = request.get("rules") or {}
    return WALL_BACKSTOP * float(rules.get("max_seconds") or DEFAULT_MAX_SECONDS) + WATCHDOG_GRACE_S


def no_window_flags() -> int:
    """Windows: start the engine without a console window. The app itself runs without a console
    (pythonw.exe), so each Java process would otherwise open its own terminal window."""
    if sys.platform != "win32":
        return 0
    return int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))


# An engine is replaced by a fresh one after this many games, and sooner when it says its memory is filling up
# (EngineHealth in the bridge). In a 10,000-game run each engine plays hundreds of games, and whatever builds
# up in it could crash every later game (KI-F50). Starting one takes seconds, so this costs well under 1%.
RESTART_AFTER_GAMES = 200


class Bridge:
    def __init__(self, config: BridgeConfig, stderr_path: Path | None = None):
        self._aborted = False
        self.config = config
        self._stderr_path = stderr_path
        self._proc: subprocess.Popen[str] | None = None
        self.engine_version: str = ""
        self.games_played = 0  # by the current JVM
        self.start()

    def start(self) -> None:
        cmd = [
            self.config.java,
            *FIXED_JAVA_OPTS,
            *self.config.java_opts,
            f"-Dmtgsim.forge.assets={self.config.forge_assets}",
            "-jar",
            str(self.config.jar),
        ]
        self.games_played = 0
        stderr = open(self._stderr_path, "a") if self._stderr_path else subprocess.DEVNULL  # noqa: SIM115
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=stderr,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            cwd=self.config.forge_assets,
            creationflags=no_window_flags(),
        )
        ready = self._read()
        if ready.get("type") != "ready":
            raise BridgeError(f"bridge did not start: {ready}")
        self.engine_version = str(ready.get("engine_version", ""))

    def abort(self) -> None:
        """Kill the JVM now (a cancelled run). The game it was playing fails with a "stopped" error, and
        the next request starts a fresh JVM."""
        self._aborted = True
        self.abort_proc()

    def abort_proc(self) -> None:
        proc = self._proc
        if proc is not None and proc.poll() is None:
            proc.kill()

    def alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _exit_reason(self) -> str:
        """Why the JVM went away: its exit code, a hint for the common codes, and its last stderr lines."""
        assert self._proc is not None
        try:
            code: int | None = self._proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            code = None
        msg = f"bridge exited (code {code})"
        if code in (137, -9):
            msg += ": killed, most likely out of memory (each bridge needs about 1.5 GB)"
        elif code == 1 or code == 127:
            msg += ": Java failed to start; check MTGSIM_BRIDGE_JAR, MTGSIM_FORGE_ASSETS and the Java install"
        tail = stderr_tail(self._stderr_path)
        if tail:
            msg += f". Last output: {tail}"
        return msg

    def _send(self, msg: Json) -> None:
        assert self._proc is not None and self._proc.stdin is not None
        try:
            self._proc.stdin.write(json.dumps(msg) + "\n")
            self._proc.stdin.flush()
        except OSError as e:  # the JVM has died (a broken pipe): fail this game, the next one restarts it
            raise BridgeError(self._exit_reason()) from e

    def _read(self) -> Json:
        assert self._proc is not None and self._proc.stdout is not None
        while True:
            line = self._proc.stdout.readline()
            if not line:
                raise BridgeError(self._exit_reason())
            try:
                result = json.loads(line)
            except ValueError:
                result = None
            if isinstance(result, dict):
                return result
            # not a protocol line (something in Java printed to stdout): skip it, don't fail the game
            log.warning("bridge printed a line that isn't JSON: %.200s", line.rstrip())

    def _request(
        self, msg: Json, done_type: str, on_event: EventSink | None, deadline_s: float | None = None
    ) -> Json:
        if not self.alive():
            try:
                self.start()
            except BridgeError:
                if self._aborted:
                    self._aborted = False
                    raise BridgeError(f"{STOPPED}: the run was cancelled") from None
                self.start()  # usually starts on a second try (KI-16)
        if self._aborted:  # cancelled while the JVM was starting
            self._aborted = False
            self.abort_proc()
            raise BridgeError(f"{STOPPED}: the run was cancelled")
        if deadline_s is None:
            return self._exchange(msg, done_type, on_event)
        # The bridge stops a game at max_seconds itself, but a JVM that hangs outright (out of heap and
        # stuck in garbage collection, or a Forge deadlock) never answers. Kill it at the deadline so the
        # game is recorded as failed, the run moves on and the next request starts a fresh JVM (KI-17).
        fired = threading.Event()
        proc = self._proc

        def kill() -> None:
            fired.set()
            if proc is not None and proc.poll() is None:
                proc.kill()

        timer = threading.Timer(deadline_s, kill)
        timer.daemon = True
        timer.start()
        try:
            return self._exchange(msg, done_type, on_event)
        except BridgeError as e:
            if self._aborted:
                self._aborted = False
                self._proc = None
                raise BridgeError(f"{STOPPED}: the run was cancelled") from e
            if fired.is_set():
                self._proc = None
                raise GameHung(
                    f"game did not finish within {deadline_s:.0f} s, so its bridge was restarted ({e})"
                ) from e
            raise
        finally:
            timer.cancel()

    def _exchange(self, msg: Json, done_type: str, on_event: EventSink | None) -> Json:
        self._send(msg)
        while True:
            reply = self._read()
            kind = reply.get("type")
            if kind == "event":
                if on_event is not None:
                    on_event(reply["event"])
            elif kind == done_type:
                return reply
            elif kind == "error":
                raise (BadRequest if reply.get("bad_request") else BridgeError)(str(reply.get("message")))
            elif kind == "fatal":
                self.close()
                raise BridgeError(f"bridge failed: {reply.get('message')}")

    def run_game(self, request: Json, on_event: EventSink | None = None) -> Json:
        msg = {"cmd": "run_game", **request, "events": on_event is not None}
        try:
            result = self._request(msg, "result", on_event, game_deadline(request))
        finally:
            self.games_played += 1
        why = result.pop("restart", None)
        if why or self.games_played >= RESTART_AFTER_GAMES:
            log.info("replacing an engine after %s games (%s)", self.games_played, why or "routine")
            self.close()  # the next game starts a new one
        return result

    def run_puzzle(self, request: Json, on_event: EventSink | None = None) -> Json:
        msg = {"cmd": "run_puzzle", **request, "events": on_event is not None}
        return self._request(msg, "puzzle_result", on_event)

    def close(self) -> None:
        if self._proc is None:
            return
        try:
            if self._proc.poll() is None:
                self._send({"cmd": "quit"})
                self._proc.wait(timeout=10)
        except (OSError, subprocess.TimeoutExpired, AssertionError, BridgeError):
            self._proc.kill()
        self._proc = None

    def __enter__(self) -> Bridge:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


class BridgePool:
    """A fixed set of warm bridges. ``map_games`` runs requests in parallel, one per bridge."""

    def __init__(self, config: BridgeConfig, size: int, stderr_dir: Path | None = None):
        if size < 1:
            raise ValueError("pool size must be at least 1")
        self._free: queue.Queue[Bridge] = queue.Queue()
        self._all: list[Bridge] = []
        lock = threading.Lock()

        def start(i: int) -> None:
            log = stderr_dir / f"bridge-{i}.log" if stderr_dir else None
            try:
                b = Bridge(config, log)
            except BridgeError:
                # a JVM that dies while loading cards usually starts on a second try (KI-16)
                b = Bridge(config, log)
            with lock:
                self._all.append(b)
            self._free.put(b)

        with ThreadPoolExecutor(size) as ex:
            list(ex.map(start, range(size)))
        self.size = size
        self.engine_version = self._all[0].engine_version
        self._stopping = threading.Event()
        self._busy: set[Bridge] = set()
        self._busy_lock = threading.Lock()

    def run_game(self, request: Json, on_event: EventSink | None = None) -> Json:
        return self._run_on_free(request, (lambda _req: on_event) if on_event else None)

    def _run_on_free(self, request: Json, on_event: Callable[[Json], EventSink | None] | None) -> Json:
        b = self._free.get()
        try:
            with self._busy_lock:
                if self._stopping.is_set():
                    raise BridgeError(f"{STOPPED}: the run was cancelled")
                b._aborted = False  # a stale abort from a game that finished as it was cancelled
                self._busy.add(b)
            return self._play(b, request, on_event)
        finally:
            with self._busy_lock:
                self._busy.discard(b)
            self._free.put(b)

    def _play(self, b: Bridge, request: Json, on_event: Callable[[Json], EventSink | None] | None) -> Json:
        """Play a game, and once more on a fresh engine if it crashed on one that had played others: the
        engine may have been the problem (out of memory), and then every later game would crash too. A game
        that crashes on a fresh engine as well is a real crash and is returned as it is. The seed is the
        same, so the replay is the game the run asked for."""

        def attempt() -> Json:
            sink = on_event(request) if on_event else None
            try:
                return b.run_game(request, sink)
            finally:
                # the game is over: a sink with a ``finished`` hook stops showing it as being played now,
                # not when the caller gets round to it
                finished = getattr(sink, "finished", None)
                if callable(finished):
                    finished()

        # a game can't be blamed on earlier ones if the engine hasn't played any (it is fresh, or about to be)
        used = b.alive() and b.games_played > 0
        try:
            result = attempt()
            if not used or result.get("end_reason") != "error":
                return result
            why = str(result.get("error"))
        except (BadRequest, GameHung):
            raise
        except BridgeError as e:
            if not used or self._stopping.is_set() or str(e).startswith(STOPPED):
                raise
            why = str(e)
        if self._stopping.is_set():
            raise BridgeError(f"{STOPPED}: the run was cancelled")
        log.warning("game %s crashed; playing it again on a fresh engine: %s", request.get("game_id"), why)
        b.close()
        return attempt()

    def abort(self) -> None:
        """Stop the games in progress now (a cancelled run): their JVMs are killed and restart on the
        next game, and games not yet started fail at once until ``map_games`` returns."""
        with self._busy_lock:
            self._stopping.set()
            busy = list(self._busy)
        for b in busy:
            b.abort()

    def map_games(
        self, requests: Iterable[Json], on_event: Callable[[Json], EventSink | None] | None = None
    ) -> Iterator[tuple[Json, Json | BridgeError]]:
        """Yields (request, result or error) as each game finishes, so progress moves even while one long
        game is still running. Games run in parallel; callers use the request to tell them apart.

        ``requests`` is read one at a time, just as an engine is ready to play the next game, so a
        generator can decide when to stop (a run with a time limit ends that way)."""

        def one(req: Json) -> tuple[Json, Json | BridgeError]:
            try:
                # wait for a free engine before the game counts as started (its live log is opened)
                return req, self._run_on_free(req, on_event)
            except BridgeError as e:
                return req, e
            except Exception as e:  # anything else fails this game, not the whole run
                log.exception("game %s failed", req.get("game_id"))
                return req, BridgeError(f"{type(e).__name__}: {e}")

        waiting = iter(requests)
        waiting_lock = threading.Lock()
        closed = threading.Event()
        done: queue.Queue[tuple[Json, Json | BridgeError] | None] = queue.Queue()

        def play() -> None:
            try:
                while not closed.is_set():
                    with waiting_lock:
                        req = next(waiting, None)
                    if req is None:
                        return
                    done.put(one(req))
            finally:
                done.put(None)  # this engine has no more games

        # Closing the generator early (a cancelled run) drops the games that haven't started; the
        # ones already running finish first.
        ex = ThreadPoolExecutor(self.size, thread_name_prefix="Game mtgsim pool")
        try:
            players = [ex.submit(play) for _ in range(self.size)]
            playing = self.size
            while playing:
                item = done.get()
                if item is None:
                    playing -= 1
                else:
                    yield item
            for p in players:
                p.result()  # an error from ``requests`` itself
        finally:
            closed.set()
            ex.shutdown(wait=True, cancel_futures=True)
            self._stopping.clear()  # the pool is warm for the next run

    def close(self) -> None:
        for b in self._all:
            b.close()

    def __enter__(self) -> BridgePool:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
