"""Play the same seeded games in two separate engine pools and compare the event logs byte for byte.

    python scripts/determinism_check.py --decks data/decks/*.txt --seeds 20 --workers 4

Uses ``MTGSIM_BRIDGE_JAR`` and ``MTGSIM_FORGE_ASSETS``. Runs the second pass with games in reverse
order, so each game runs in a different JVM, after different games and next to different load.
Exits 1 if any game differs.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.decks.parser import parse_decklist  # noqa: E402
from app.engine.bridge import BridgeConfig, BridgePool  # noqa: E402
from app.runs.rules import preset  # noqa: E402
from app.runs.seats import game_seed, seat_orders  # noqa: E402


def play(pool: BridgePool, requests: list[dict]) -> dict[str, tuple[list[str], dict]]:
    logs: dict[str, list[str]] = {}

    def sink(req: dict):  # type: ignore[no-untyped-def]
        buf: list[str] = []
        logs[req["game_id"]] = buf
        return lambda ev: buf.append(json.dumps(ev, sort_keys=True))

    out = {}
    for req, res in pool.map_games(requests, sink):
        if isinstance(res, Exception):
            raise SystemExit(f"game {req['game_id']} failed: {res}")
        res.pop("duration_ms", None)
        out[req["game_id"]] = (logs[req["game_id"]], res)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--decks", nargs="+", required=True)
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--run-seed", type=int, default=7)
    args = ap.parse_args()

    decks = [parse_decklist(Path(p).read_text(), name=Path(p).stem).to_bridge() for p in args.decks]
    rules = preset("standard", "4p" if len(decks) == 4 else "1v1").to_bridge()
    orders = seat_orders(len(decks), args.seeds).orders
    requests = [
        {
            "game_id": f"{i:03d}",
            "decks": decks,
            "seat_order": orders[i],
            "rules": rules,
            "seed": game_seed(args.run_seed, i),
        }
        for i in range(args.seeds)
    ]
    config = BridgeConfig.from_env()
    with BridgePool(config, args.workers) as pool:
        first = play(pool, requests)
    with BridgePool(config, args.workers) as pool:
        second = play(pool, list(reversed(requests)))
    different = [gid for gid in first if first[gid] != second[gid]]
    for gid in different:
        a, b = first[gid][0], second[gid][0]
        at = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
        print(f"game {gid}: logs differ from event {at} ({len(a)} vs {len(b)} events)")
    print(f"{len(first) - len(different)}/{len(first)} games identical")
    return 1 if different else 0


if __name__ == "__main__":
    sys.exit(main())
