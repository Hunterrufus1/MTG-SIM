"""End-to-end check through the HTTP API: add decks, run a batch, read the report.

Needs a running app (``mtgsim app --window none``, or the downloaded app). Usage:

    python scripts/api_smoke.py --app http://127.0.0.1:8765 --games 10

Prints the id of the finished run last, so the browser smoke test can open its report.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default="http://127.0.0.1:8765")
    ap.add_argument("--games", type=int, default=10)
    ap.add_argument("--timeout", type=int, default=3600)
    ap.add_argument("--decks", nargs="+", default=["elves", "wizards", "dragons", "deathtoll"])
    args = ap.parse_args()
    c = httpx.Client(base_url=f"{args.app.rstrip('/')}/api", timeout=60)
    status = c.get("/app/status").json()
    print("mtg-sim", status["version"], "engines", status["engines"], "cards", status["cards"]["cards"])
    if status["engine_problem"]:
        print(status["engine_problem"])
        return 1

    ids = []
    for name in args.decks:
        text = (ROOT / "data" / "decks" / f"{name}.txt").read_text()
        r = c.post("/decks", json={"text": text, "name": name})
        r.raise_for_status()
        ids.append(r.json()["id"])
    print("decks", ids)

    run_in = {"deck_ids": ids, "game_count": args.games, "seed": 2026, "notify": True, "force": True}
    r = c.post("/runs", json=run_in)
    if r.status_code != 201:
        print(r.status_code, r.text)
        return 1
    run = r.json()
    print(f"run {run['id']} queued")
    start = time.time()
    while True:
        got = c.get(f"/runs/{run['id']}").json()
        if got["status"] in ("finished", "failed", "cancelled"):
            break
        if time.time() - start > args.timeout:
            print("timed out", got)
            return 1
        print(f"  {got['status']} {got['games_done']}/{got['game_count']}", flush=True)
        time.sleep(10)
    print("status", got["status"], "in", round(time.time() - start), "s", got.get("error") or "")
    if got["status"] != "finished":
        return 1
    rep = c.get(f"/runs/{run['id']}/stats").json()["stats"]
    for i, d in enumerate(rep["decks"]):
        w = rep["win_rate"][i]
        print(f"  {d:<10} {100 * w['rate']:5.1f}% [{100 * w['low']:.1f}-{100 * w['high']:.1f}]")
    ok = rep["games"] == got["games_done"] and all(
        0 <= w["low"] <= w["rate"] <= w["high"] <= 1 for w in rep["win_rate"]
    )
    print("OK" if ok else "FAILED")
    print(run["id"])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
