"""The bridge pool hands back games as they finish, using a fake ``java``."""

import stat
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
