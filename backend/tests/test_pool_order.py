"""The bridge pool hands back games as they finish, using a fake ``java``."""

import stat
from collections.abc import Iterator
from pathlib import Path

from app.engine.bridge import BridgeConfig, BridgePool

FAKE = """#!/bin/sh
echo '{"type":"ready","engine_version":"fake"}'
while read line; do
  case "$line" in
    *quit*) exit 0 ;;
    *slow*) sleep 1; echo '{"type":"result","game":"slow"}' ;;
    *) echo '{"type":"result","game":"fast"}' ;;
  esac
done
"""


def test_pool_yields_games_as_they_finish(tmp_path: Path) -> None:
    """A long game doesn't hold back the ones after it, so run progress keeps moving."""
    script = tmp_path / "java"
    script.write_text(FAKE)
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    cfg = BridgeConfig(jar=tmp_path / "x.jar", forge_assets=tmp_path, java=str(script), java_opts=())
    pool = BridgePool(cfg, 2)
    try:
        got = [res["game"] for _, res in pool.map_games([{"game_id": "slow"}, {"game_id": "fast"}])]
    finally:
        pool.close()
    assert got == ["fast", "slow"]


def test_pool_asks_for_a_game_only_when_an_engine_is_free(tmp_path: Path) -> None:
    """A run with a time limit stops by not offering another game, so none may be taken in advance."""
    script = tmp_path / "java"
    script.write_text(FAKE)
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    cfg = BridgeConfig(jar=tmp_path / "x.jar", forge_assets=tmp_path, java=str(script), java_opts=())
    pool = BridgePool(cfg, 2)
    asked: list[int] = []

    def games() -> Iterator[dict[str, str]]:
        for i in range(50):
            asked.append(i)
            yield {"game_id": f"slow {i}"}

    try:
        results = pool.map_games(games())
        next(results)
        assert len(asked) <= 4  # two played, at most two more started
        results.close()  # type: ignore[attr-defined]
        assert len(asked) <= 4  # stopping early starts nothing else
        # the pool is ready for the next run
        assert len(list(pool.map_games([{"game_id": "a"}, {"game_id": "b"}, {"game_id": "c"}]))) == 3
    finally:
        pool.close()
