"""mtgsim command line.

mtgsim run --decks a.txt b.txt c.txt d.txt --games 100 --rules standard
mtgsim benchmark [--games 200] [--mc] [--compare data/benchmarks/x.json]
mtgsim benchmark --archetypes [--games-per-pair 6] [--compare data/benchmarks/archetypes-x.json]
mtgsim puzzles [--dir data/puzzles]
mtgsim cards sync [--file oracle-cards.jsonl] [--aliases-file unique-artwork.jsonl]
mtgsim app [--port 8765] [--window app|browser|none]   # the app on this computer
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from app.config import cpu_count
from app.decks.parser import ParsedDeck, parse_decklist
from app.runs.benchmark import GAMES, SEED
from app.runs.rules import Rules, custom, preset


def _load_decks(paths: Sequence[str]) -> list[ParsedDeck]:
    decks = []
    for p in paths:
        path = Path(p)
        decks.append(parse_decklist(path.read_text(encoding="utf-8"), name=path.stem))
    return decks


def _rules(args: argparse.Namespace, players: int) -> Rules:
    r = preset(args.rules, "4p" if players == 4 else "1v1")
    changes: dict[str, Any] = {}
    for item in args.set or []:
        key, _, value = item.partition("=")
        if value.lower() in ("true", "on", "false", "off"):
            changes[key] = value.lower() in ("true", "on")
        elif key == "banned_list":
            changes[key] = value
        else:
            changes[key] = int(value)
    return custom(r, **changes) if changes else r


def _validate(decks: Sequence[ParsedDeck], rules: Rules, scryfall_json: str | None) -> bool:
    from app.cards.scryfall import CardIndex, read_cards
    from app.decks.validate import use_oracle_names, validate_deck

    index = None
    if scryfall_json:
        index = CardIndex.from_scryfall_json(read_cards(Path(scryfall_json)))
    elif os.environ.get("MTGSIM_DATABASE_URL"):
        from app.models.base import make_engine

        index = CardIndex.from_engine(make_engine())
    ok = True
    for d in decks:
        errors = list(d.errors)
        warnings: list[str] = []
        if index is not None:
            for printed, oracle in use_oracle_names(d, index):
                print(f"  {d.name}: {printed} -> {oracle}", file=sys.stderr)
            v = validate_deck(d, index, rules.banned_list, rules.color_identity_check)
            errors, warnings = v.errors, v.warnings
        for w in warnings:
            print(f"  {d.name}: warning: {w}", file=sys.stderr)
        for e in errors:
            print(f"  {d.name}: {e}", file=sys.stderr)
        ok = ok and not errors
    if index is None:
        print(
            "note: no card data (set MTGSIM_DATABASE_URL or --scryfall-json), so banned list and colour "
            "identity were not checked",
            file=sys.stderr,
        )
    return ok


def _pct(r: dict[str, Any]) -> str:
    return f"{100 * r['rate']:5.1f}% [{100 * r['low']:4.1f}-{100 * r['high']:4.1f}]"


def print_report(rep: dict[str, Any], blunders: list[dict[str, Any]] | None = None) -> None:
    n = rep["games"]
    print()
    if rep["rough"]:
        print(f"ROUGH READ ONLY: {n} games is too few for firm conclusions.")
    if rep.get("seat_note"):
        print(f"Note: {rep['seat_note']}")
    print(f"{n} games, {rep['players']} players. Expected win rate {100 * rep['expected_win_rate']:.0f}%.")
    print(f"Draws: {_pct(rep['draw_rate'])}   End reasons: {rep['end_reasons']}")
    gl = rep["game_length"]
    if gl["mean_rounds"] is not None:
        print(f"Game length: {gl['mean_rounds']:.1f} rounds, {gl['mean_seconds']:.1f} s on average")
    print()
    width = max(len(d) for d in rep["decks"])
    print(f"{'Deck':<{width}}  Win rate (95% CI)     Mean win rnd  Mulligans  Keep-7")
    for i, d in enumerate(rep["decks"]):
        wt = rep["win_turn"]["by_slot"][i]
        mean = f"{wt['mean']:.1f}" if wt["mean"] is not None else "-"
        mu = rep["mulligans"][i]
        mm = f"{mu['mean']:.2f}" if mu["mean"] is not None else "-"
        print(
            f"{d:<{width}}  {_pct(rep['win_rate'][i])}  {mean:>12}  {mm:>9}  "
            f"{100 * mu['keep_7']['rate']:5.1f}%"
        )
    print()
    print(
        "Win types: "
        + ", ".join(f"{k} {_pct(v).strip()}" for k, v in rep["win_type"].items() if v["successes"])
    )
    if "elimination_order" in rep:
        print()
        print("Out 1st / 2nd / 3rd:")
        for i, d in enumerate(rep["decks"]):
            eo = rep["elimination_order"][i]
            print(f"  {d:<{width}}  " + "  ".join(f"{100 * eo[k]['rate']:5.1f}%" for k in sorted(eo)))
    if "by_seat" in rep:
        bs = rep["by_seat"]
        print()
        print("Win rate by seat (seat 1 goes first):")
        for i, d in enumerate(rep["decks"]):
            print(f"  {d:<{width}}  " + "  ".join(f"{100 * r['rate']:5.1f}%" for r in bs["table"][i]))
        print(
            f"  First seat wins {_pct(bs['first_seat'])}; "
            f"advantage {100 * bs['first_seat_advantage']:+.1f} pts"
        )
    if blunders:
        print()
        print("AI blunders per 100 turns (heuristic): missed lethal / unused mana / bad attack")
        for i, d in enumerate(rep["decks"]):
            b = blunders[i]["per_100_turns"]
            vals = "  ".join(
                f"{b[k]:5.1f}" if b[k] is not None else "    -"
                for k in ("missed_lethal", "unused_mana", "bad_attack")
            )
            print(f"  {d:<{width}}  {vals}")


def print_card_win_rates(rep: dict[str, Any], shown: int) -> None:
    """Best and worst cards by win rate when drawn, among cards drawn in 30+ games."""
    from app.stats.cards import MIN_GAMES

    print()
    print(f"Win rate when drawn (basic lands and commanders left out; cards drawn in {MIN_GAMES}+ games):")
    for i, d in enumerate(rep["decks"]):
        rows = [r for r in rep["card_win_rate"][i] if not r["low_sample"]]
        hidden = len(rep["card_win_rate"][i]) - len(rows)
        print(f"  {d}: {len(rows)} cards shown, {hidden} drawn in too few games")
        rows.sort(key=lambda r: -r["delta"])
        picks = rows if len(rows) <= 2 * shown else rows[:shown] + rows[-shown:]
        for r in picks:
            print(
                f"    {r['card'][:32]:<32} drawn {r['games_drawn']:>4}  {_pct(r['rate_drawn'])}  "
                f"not drawn {100 * r['rate_not_drawn']['rate']:5.1f}%  delta {100 * r['delta']:+5.1f}"
            )


def cmd_run(args: argparse.Namespace) -> int:
    from app.engine.bridge import BridgeConfig, BridgePool
    from app.runs.batch import run_batch
    from app.runs.report import full_report
    from app.stats.model import summarize

    if len(args.decks) not in (2, 4):
        print("give 2 or 4 decks", file=sys.stderr)
        return 2
    if args.minutes is not None and args.games is not None:
        print("give --games or --minutes, not both", file=sys.stderr)
        return 2
    games = None if args.minutes is not None else 10 if args.games is None else args.games
    if (games is not None and games < 1) or (args.minutes is not None and args.minutes <= 0):
        print("--games must be at least 1 and --minutes more than 0", file=sys.stderr)
        return 2
    decks = _load_decks(args.decks)
    rules = _rules(args, len(decks))
    if not _validate(decks, rules, args.scryfall_json) and not args.force:
        print("deck errors above; fix them or pass --force", file=sys.stderr)
        return 1
    seed = args.seed if args.seed is not None else random.SystemRandom().randrange(1, 2**31)
    out = Path(args.out or f"runs/run-{seed}")
    workers = args.workers or max(1, min(cpu_count(), games or cpu_count()))
    size = f"{games} games" if games is not None else f"as many games as fit in {args.minutes:g} min"
    print(f"Running {size}, seed {seed}, {workers} worker(s), rules {rules.preset}. Output: {out}")

    def progress(done: int, total: int | None, rec: Any) -> None:
        status = "ok" if rec.result else f"FAILED: {rec.error}"
        of = f"/{total}" if total else ""
        print(f"  game {done}{of} ({rec.index}) {status}", file=sys.stderr)

    out.mkdir(parents=True, exist_ok=True)
    with BridgePool(BridgeConfig.from_env(), workers, stderr_dir=out) as pool:
        res = run_batch(
            pool,
            decks,
            rules,
            games,
            seed,
            out,
            args.ai_profile,
            progress,
            time_limit_s=None if args.minutes is None else args.minutes * 60,
        )
    finished = sorted(res.finished, key=lambda r: r.index)
    games = [summarize(r.index, r.result) for r in finished if r.result is not None]
    by_index = {r.index: r for r in finished}
    usage = [(g, u) for g in games if (u := by_index[g.index].cards) is not None]
    blunder_pairs = [(r.seat_order, r.blunders) for r in finished if r.blunders]
    rep, _ = full_report(games, [d.name for d in decks], res.seat_note, blunder_pairs, usage)
    rep["failed_games"] = [{"index": r.index, "error": r.error} for r in res.records if r.error]
    rep["wall_seconds"] = res.wall_seconds
    blunders = rep["blunders"]
    (out / "report.json").write_text(json.dumps(rep, indent=2))
    print_report(rep, blunders)
    print_card_win_rates(rep, args.cards_shown)
    if rep["failed_games"]:
        print(f"\n{len(rep['failed_games'])} game(s) failed; see report.json", file=sys.stderr)
    print(f"\nWall time {res.wall_seconds:.0f} s. Report: {out / 'report.json'}")
    return 0 if not rep["failed_games"] else 1


def cmd_archetype_benchmark(args: argparse.Namespace) -> int:
    from app.engine.bridge import BridgeConfig, BridgePool
    from app.runs import archetypes
    from app.runs.batch import ai_version, run_batch

    names = list(archetypes.DECKS)
    decks = _load_decks([str(p) for p in archetypes.deck_paths(Path(args.decks_dir))])
    per_pair = args.games_per_pair or archetypes.GAMES_PER_PAIR
    seed = args.seed if args.seed != SEED else archetypes.SEED
    rules = preset("standard", "1v1")
    version = ai_version(args.mc)
    out = Path(args.out or f"runs/archetypes-{version}")
    pairs = archetypes.pairs(len(decks))
    workers = args.workers or max(1, min(cpu_count(), per_pair))
    print(
        f"Archetype benchmark {version}: {len(pairs)} pairs x {per_pair} games, seed {seed}, "
        f"{workers} worker(s). Output: {out}"
    )
    games: list[dict[str, Any]] = []
    failed = 0
    wall = 0.0
    out.mkdir(parents=True, exist_ok=True)
    with BridgePool(BridgeConfig.from_env(), workers, stderr_dir=out) as pool:
        for n, (i, j) in enumerate(pairs, 1):
            res = run_batch(
                pool,
                [decks[i], decks[j]],
                rules,
                per_pair,
                archetypes.pair_seed(seed, i, j),
                out / f"{names[i]}-vs-{names[j]}",
                ai_flat_mc=args.mc,
            )
            wall += res.wall_seconds
            failed += len(res.records) - len(res.finished)
            for r in res.finished:
                play = archetypes.play_stats(archetypes.read_events(r.log_path)) if r.log_path else {}
                games.append({"decks": (i, j), "result": r.result, "play": play})
            print(f"  {n}/{len(pairs)} {names[i]} vs {names[j]} done", file=sys.stderr)
    summary = archetypes.summarize(names, list(archetypes.DECKS.values()), games, version, seed, per_pair)
    summary["failed_games"] = failed
    summary["wall_seconds"] = round(wall)
    summary["workers"] = workers
    path = Path(args.json or out / "archetypes.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary, indent=2) + "\n")
    print("\n" + "\n".join(archetypes.lines(summary)))
    print(f"Summary: {path}")
    if args.compare:
        old = json.loads(Path(args.compare).read_text())
        print("\n" + "\n".join(archetypes.compare(old, summary)))
    return 0 if not failed else 1


def cmd_benchmark(args: argparse.Namespace) -> int:
    if args.archetypes:
        return cmd_archetype_benchmark(args)
    from app.engine.bridge import BridgeConfig, BridgePool
    from app.runs import benchmark
    from app.runs.batch import ai_version, run_batch

    decks = _load_decks([str(p) for p in benchmark.pod_paths(Path(args.decks_dir))])
    rules = preset("standard", "4p")
    version = ai_version(args.mc, args.mc_one_seat)
    out = Path(args.out or f"runs/benchmark-{version}")
    workers = args.workers or max(1, min(cpu_count(), args.games))
    print(f"Benchmark {version}: {args.games} games, seed {args.seed}, {workers} worker(s). Output: {out}")

    def progress(done: int, total: int | None, rec: Any) -> None:
        status = "ok" if rec.result else f"FAILED: {rec.error}"
        print(f"  game {done}/{total} ({rec.index}) {status}", file=sys.stderr)

    out.mkdir(parents=True, exist_ok=True)
    with BridgePool(BridgeConfig.from_env(), workers, stderr_dir=out) as pool:
        res = run_batch(
            pool,
            decks,
            rules,
            args.games,
            args.seed,
            out,
            progress=progress,
            ai_flat_mc=args.mc,
            flat_mc_one_seat=args.mc_one_seat,
        )
    games = [
        {"seat_order": r.seat_order, "result": r.result, "blunders": r.blunders, "plans": r.plans}
        for r in res.finished
        if r.blunders is not None
    ]
    summary = benchmark.summarize([d.name for d in decks], games, version, args.seed, args.mc)
    summary["failed_games"] = len(res.records) - len(res.finished)
    summary["wall_seconds"] = round(res.wall_seconds)
    summary["workers"] = workers
    path = Path(args.json or out / "benchmark.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"\nBlunders per 100 turns: {summary['overall']['total_per_100_turns']}")
    for d in summary["decks"]:
        print(f"  {d['deck']:<10} {d['archetype']:<9} {d['total_per_100_turns']}  win {d['win_rate']}")
    print(f"Seconds per game: {summary['seconds_per_game']}. Summary: {path}")
    if args.mc_one_seat:
        print("\n" + "\n".join(benchmark.look_ahead_lines(summary)))
    if args.compare:
        old = json.loads(Path(args.compare).read_text())
        print("\n" + "\n".join(benchmark.compare(old, summary)))
    return 0 if not summary["failed_games"] else 1


def cmd_puzzles(args: argparse.Namespace) -> int:
    from app.engine.bridge import Bridge, BridgeConfig
    from app.puzzles.harness import load_puzzles, run_puzzle

    puzzles = load_puzzles(Path(args.dir))
    passed = 0
    results: list[bool] = []
    with Bridge(BridgeConfig.from_env()) as bridge:
        for pz in puzzles:
            outcome = run_puzzle(bridge, pz)
            passed += outcome.passed
            results.append(outcome.passed)
            mark = "PASS" if outcome.passed else "FAIL"
            print(f"{mark}  {pz.id:<28} {pz.category:<12} {outcome.detail}")
    print(f"\n{passed}/{len(puzzles)} puzzles passed")
    passing = sorted(pz.id for pz, ok in zip(puzzles, results, strict=True) if ok)
    if args.json:
        Path(args.json).write_text(json.dumps({"passed": passed, "total": len(puzzles), "passing": passing}))
    if args.baseline:
        expected = set(json.loads(Path(args.baseline).read_text(encoding="utf-8"))["passing"])
        regressed = sorted(expected - set(passing))
        improved = sorted(set(passing) - expected)
        if improved:
            print(f"newly passing (add to the baseline): {', '.join(improved)}")
        if regressed:
            print(f"REGRESSED (passed in the baseline): {', '.join(regressed)}")
            return 1
    return 0 if passed == len(puzzles) or not args.strict else 1


def cmd_cards(args: argparse.Namespace) -> int:
    from app.cards.scryfall import ScryfallError, download_oracle_cards, sync_aliases, sync_cards
    from app.models.base import make_engine

    default = Path("data/scryfall/oracle-cards.json")
    try:
        path = Path(args.file) if args.file else download_oracle_cards(default)
    except ScryfallError as e:
        print(f"couldn't download the card list: {e}", file=sys.stderr)
        print(
            "Download 'Oracle Cards' from https://scryfall.com/docs/api/bulk-data and run "
            "`mtgsim cards sync --file <that file>` instead.",
            file=sys.stderr,
        )
        return 1
    engine = make_engine()
    n = sync_cards(engine, path)
    print(f"synced {n} cards from {path}")
    if args.no_aliases:
        return 0
    # renamed printings (Secret Lair, Universes Within) live in the larger unique-artwork file
    try:
        alias_file = (
            Path(args.aliases_file)
            if args.aliases_file
            else download_oracle_cards(Path("data/scryfall/unique-artwork.json"), kind="unique_artwork")
        )
    except ScryfallError as e:
        print(
            f"couldn't download the renamed-printings list, so those names won't resolve: {e}",
            file=sys.stderr,
        )
        print(
            "Download 'Unique Artwork' from https://scryfall.com/docs/api/bulk-data and pass --aliases-file."
        )
        return 0
    a = sync_aliases(engine, alias_file)
    print(f"synced {a} renamed-printing names from {alias_file}")
    return 0


def cmd_app(args: argparse.Namespace) -> int:
    from app.config import settings
    from app.launcher import run

    return run(settings(), port=args.port, window=args.window)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="mtgsim")
    sub = ap.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="run a batch of AI games and print stats")
    run.add_argument("--decks", nargs="+", required=True, help="2 or 4 decklist text files")
    run.add_argument("--games", type=int, help="games to play (default 10)")
    run.add_argument("--minutes", type=float, help="play as many games as fit in this time instead")
    run.add_argument("--rules", default="standard", help="preset: standard or duel")
    run.add_argument(
        "--set",
        action="append",
        metavar="KEY=VALUE",
        help="override a rule, e.g. --set starting_life=30 --set commander_damage=0",
    )
    run.add_argument("--seed", type=int)
    run.add_argument("--workers", type=int, help="parallel engine processes (default: CPU count)")
    run.add_argument("--out", help="output folder (default runs/run-<seed>)")
    run.add_argument("--ai-profile", default="", help="Forge AI profile for every seat")
    run.add_argument("--scryfall-json", help="Scryfall oracle-cards file for deck validation")
    run.add_argument("--force", action="store_true", help="run even if deck validation fails")
    run.add_argument("--cards-shown", type=int, default=5, help="best and worst cards to print per deck")
    run.set_defaults(func=cmd_run)

    bench = sub.add_parser("benchmark", help="play the fixed AI benchmark pod and summarise blunders")
    bench.add_argument("--games", type=int, default=GAMES)
    bench.add_argument("--seed", type=int, default=SEED)
    bench.add_argument("--mc", action="store_true", help="turn on Forge's Monte Carlo look-ahead")
    bench.add_argument(
        "--mc-one-seat",
        action="store_true",
        help="look-ahead for one deck per game (in turn), to see whether it wins more",
    )
    bench.add_argument("--decks-dir", default="../data/decks")
    bench.add_argument("--workers", type=int)
    bench.add_argument("--out", help="run folder (default runs/benchmark-<ai version>)")
    bench.add_argument("--json", help="where to write the summary (default <out>/benchmark.json)")
    bench.add_argument("--compare", help="an earlier summary to compare against")
    bench.add_argument(
        "--archetypes",
        action="store_true",
        help="1v1 round robin of eight precons of different archetypes instead of the four-player pod",
    )
    bench.add_argument("--games-per-pair", type=int, help="archetype benchmark: games per pair (default 6)")
    bench.set_defaults(func=cmd_benchmark)

    pz = sub.add_parser("puzzles", help="run the AI puzzle suite")
    pz.add_argument("--dir", default="data/puzzles")
    pz.add_argument("--json", help="write a pass/total summary here")
    pz.add_argument("--strict", action="store_true", help="exit 1 unless every puzzle passes")
    pz.add_argument("--baseline", help="JSON with the puzzle ids expected to pass; exit 1 if any regress")
    pz.set_defaults(func=cmd_puzzles)

    cards = sub.add_parser("cards", help="card data")
    cards_sub = cards.add_subparsers(dest="cards_cmd", required=True)
    sync = cards_sub.add_parser("sync", help="download Scryfall card data into the database")
    sync.add_argument("--file", help="use this bulk file instead of downloading")
    sync.add_argument(
        "--aliases-file", help="unique-artwork (or default-cards) bulk file for renamed printings"
    )
    sync.add_argument("--no-aliases", action="store_true", help="skip the renamed-printings names")
    sync.set_defaults(func=cmd_cards)

    app = sub.add_parser(
        "app", help="start the app: its window, the web pages and the API, on this computer only"
    )
    app.add_argument("--port", type=int, help="port (default 8765, or the next free one)")
    app.add_argument(
        "--window",
        choices=("app", "browser", "none"),
        default="app",
        help="app: its own window (default); browser: a browser tab; none: serve only",
    )
    app.set_defaults(func=cmd_app)

    args = ap.parse_args(argv)
    result: int = args.func(args)
    return result


if __name__ == "__main__":
    sys.exit(main())
