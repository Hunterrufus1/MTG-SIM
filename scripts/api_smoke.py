"""End-to-end check through the HTTP API: sign in, add decks, run a batch, read the report.

Needs a running API (``mtgsim api``) and worker (``mtgsim worker``) that share a database, Redis and
an email outbox folder (``MTGSIM_OUTBOX_DIR``; no SMTP set). Usage:

    python scripts/api_smoke.py --api http://127.0.0.1:8000 --outbox storage/outbox --games 10
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent


def latest_mail(outbox: Path, to: str, after: float) -> dict[str, str]:
    deadline = time.time() + 30
    while time.time() < deadline:
        for p in sorted(outbox.glob("*.json"), reverse=True):
            if int(p.stem) / 1e9 >= after:
                m: dict[str, str] = json.loads(p.read_text())
                if m["to"] == to:
                    return m
        time.sleep(0.5)
    raise SystemExit(f"no email to {to} in {outbox}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--outbox", default="storage/outbox")
    ap.add_argument("--games", type=int, default=10)
    ap.add_argument("--email", default="smoke@example.com")
    ap.add_argument("--timeout", type=int, default=3600)
    ap.add_argument("--decks", nargs="+", default=["elves", "wizards", "dragons", "deathtoll"])
    args = ap.parse_args()
    outbox = Path(args.outbox)
    c = httpx.Client(base_url=args.api, timeout=60)

    t0 = time.time()
    c.post("/auth/magic-link", json={"email": args.email}).raise_for_status()
    token = latest_mail(outbox, args.email, t0)["text"].split("token=")[1].split()[0]
    c.post("/auth/verify", json={"token": token}).raise_for_status()
    print("signed in as", c.get("/auth/me").json()["email"])

    ids = []
    for name in args.decks:
        text = (ROOT / "data" / "decks" / f"{name}.txt").read_text()
        r = c.post("/decks", json={"text": text, "name": name})
        r.raise_for_status()
        ids.append(r.json()["id"])
    print("decks", ids)

    r = c.post("/runs", json={"deck_ids": ids, "game_count": args.games, "seed": 2026, "notify": True})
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
    mail = latest_mail(outbox, args.email, start)
    print("notified:", mail["subject"])
    ok = rep["games"] == got["games_done"] and all(
        0 <= w["low"] <= w["rate"] <= w["high"] <= 1 for w in rep["win_rate"]
    )
    share = c.post(f"/runs/{run['id']}/share").json()
    anon = httpx.get(f"{args.api}/share/{share['token']}", timeout=30).json()
    ok = ok and anon["stats"]["games"] == rep["games"]
    print("OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
