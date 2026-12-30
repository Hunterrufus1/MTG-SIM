import zipfile
from pathlib import Path

import pytest
from conftest import Env

from app.cards import forge_ai
from app.models import Card, CardGameStat, Run, RunDeck, User
from app.stats.blindspots import CardRuns, rarely_cast, total


def _scripts(root: Path) -> Path:
    folder = root / "res" / "cardsfolder"
    (folder / "w").mkdir(parents=True)
    (folder / "w" / "windfall.txt").write_text(
        "Name:Windfall\nManaCost:2 U\nTypes:Sorcery\nAI:RemoveDeck:All\n", encoding="utf-8"
    )
    (folder / "g").mkdir()
    (folder / "g" / "grapeshot.txt").write_text("Name:Grapeshot\nTypes:Sorcery\nK:Storm\n", encoding="utf-8")
    (folder / "b").mkdir()
    (folder / "b" / "birgi.txt").write_text(
        "Name:Birgi, God of Storytelling\nAI:RemoveDeck:All\nALTERNATE\nName:Harnfel, Horn of Bounty\n",
        encoding="utf-8",
    )
    return root


def test_flagged_scripts_by_front_face(tmp_path: Path) -> None:
    assets = _scripts(tmp_path / "forge")
    flagged = forge_ai.load(assets, tmp_path / "home")
    assert flagged == {"Windfall", "Birgi, God of Storytelling"}
    deck = ["Grapeshot", "Windfall", "Birgi, God of Storytelling // Harnfel, Horn of Bounty"]
    assert forge_ai.unplayable_in(deck, flagged) == [
        "Birgi, God of Storytelling // Harnfel, Horn of Bounty",
        "Windfall",
    ]


def test_flagged_permanents_are_cast_anyway(tmp_path: Path) -> None:
    folder = tmp_path / "forge" / "res" / "cardsfolder" / "x"
    folder.mkdir(parents=True)
    for name, types in (
        ("Izzet Chemister", "Creature Goblin Wizard"),
        ("Mirror of the Forebears", "Artifact"),
        ("Goblin Bombardment", "Enchantment"),
        ("Crucible of the Spirit Dragon", "Land"),
        ("Dryad Arbor", "Land Creature Forest Dryad"),
        ("Past in Flames", "Sorcery"),
        ("Rakdos Charm", "Instant"),
    ):
        script = f"Name:{name}\nTypes:{types}\nAI:RemoveDeck:All\n"
        (folder / f"{name[:5]}.txt").write_text(script, encoding="utf-8")
    # the simulator's AI casts flagged creatures, artifacts and enchantments (Forge patch 0018): not listed
    assert forge_ai.load(tmp_path / "forge", None) == {
        "Crucible of the Spirit Dragon",
        "Dryad Arbor",
        "Past in Flames",
        "Rakdos Charm",
    }


def test_wheels_and_past_in_flames_are_cast_by_rule(tmp_path: Path) -> None:
    folder = tmp_path / "forge" / "res" / "cardsfolder" / "x"
    folder.mkdir(parents=True)
    for name, oracle in (
        (
            "Windfall",
            "Each player discards their hand, then draws cards equal to the greatest number of cards a "
            "player discarded this way.",
        ),
        (
            "Past in Flames",
            "Each instant and sorcery card in your graveyard gains flashback until end of turn.",
        ),
        (
            "Dark Deal",
            "Each player discards all the cards in their hand, then draws that many cards minus one.",
        ),
    ):
        script = f"Name:{name}\nTypes:Sorcery\nAI:RemoveDeck:All\nOracle:{oracle}\n"
        (folder / f"{name[:5]}.txt").write_text(script, encoding="utf-8")
    # the simulator's AI casts these two when they pay off (Forge patch 0020): only Dark Deal is listed
    assert forge_ai.load(tmp_path / "forge", None) == {"Dark Deal"}


def test_cache_is_reused_until_the_scripts_change(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assets = _scripts(tmp_path / "forge")
    home = tmp_path / "home"
    assert forge_ai.load(assets, home) == {"Windfall", "Birgi, God of Storytelling"}
    assert (home / forge_ai.CACHE_FILE).is_file()
    monkeypatch.setattr(forge_ai, "scan", lambda source: pytest.fail("read the scripts again"))
    assert forge_ai.load(assets, home) == {"Windfall", "Birgi, God of Storytelling"}
    monkeypatch.undo()
    folder = assets / "res" / "cardsfolder" / "p"
    folder.mkdir()
    (folder / "past.txt").write_text("Name:Past in Flames\nAI:RemoveDeck:All\n", encoding="utf-8")
    assert "Past in Flames" in forge_ai.load(assets, home)


def test_zipped_scripts_and_no_scripts(tmp_path: Path) -> None:
    res = tmp_path / "forge" / "res"
    res.mkdir(parents=True)
    with zipfile.ZipFile(res / "cardsfolder.zip", "w") as z:
        z.writestr("w/windfall.txt", "Name:Windfall\nAI:RemoveDeck:All\n")
        z.writestr("o/opt.txt", "Name:Opt\n")
    assert forge_ai.load(tmp_path / "forge", None) == {"Windfall"}
    assert forge_ai.load(tmp_path / "nothing", None) == frozenset()


def test_rarely_cast() -> None:
    cards = total(
        [
            ("Windfall", 8, 0),
            ("Windfall", 6, 0),  # a second run of the same deck adds up: 14 drawn, 0 cast
            ("Grapeshot", 12, 6),  # cast in half: fine
            ("Negate", 20, 1),  # an instant: holding it is often right
            ("Opt", 9, 0),  # drawn in too few games to judge
            ("Mizzix's Mastery", 20, 5),  # 25%: on the line, listed
        ]
    )
    out = rarely_cast(cards, type_lines={"Negate": "Instant"})
    assert [r["card"] for r in out] == ["Windfall", "Mizzix's Mastery"]
    assert out[0] == {"card": "Windfall", "games_drawn": 14, "games_cast": 0, "cast_share": 0.0}
    assert (
        rarely_cast(cards, skip=["Windfall"], type_lines={"Negate": "Instant"})[0]["card"]
        == "Mizzix's Mastery"
    )
    assert rarely_cast([CardRuns("X", 10, 3)]) == []
    # a land is played, not cast; a spell with a land on the back is still a spell
    faces = {"Bojuka Bog": "Land", "Boggart Trawler": "Creature — Goblin // Land"}
    found = rarely_cast([CardRuns("Bojuka Bog", 10, 0), CardRuns("Boggart Trawler", 10, 0)], type_lines=faces)
    assert [r["card"] for r in found] == ["Boggart Trawler"]


def test_blind_spots_route(env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assets = _scripts(tmp_path / "forge")
    monkeypatch.setenv("MTGSIM_FORGE_ASSETS", str(assets))
    forge_ai.unplayable_names.cache_clear()
    monkeypatch.setattr(forge_ai, "load", lambda a, home: forge_ai.scan(a / "res" / "cardsfolder"))
    try:
        text = (
            "Commander\n1 Codie\nDeck\n1 Windfall\n1 Grapeshot\n1 Dark Deal\n"
            "1 Birgi, God of Storytelling // Harnfel, Horn of Bounty\n1 Negate\n94 Island\n"
        )
        deck = env.client.post("/decks", json={"text": text, "name": "Storm"}).json()
        empty = env.client.get(f"/decks/{deck['id']}/ai-blind-spots").json()
        assert empty == {
            "unplayable": ["Birgi, God of Storytelling // Harnfel, Horn of Bounty", "Windfall"],
            "rarely_cast": [],
            "runs": 0,
        }
        with env.sessions() as db:
            user = db.query(User).one()
            run = Run(user_id=user.id, format="1v1", rules={}, game_count=20, ai_version="x", seed=1)
            db.add(run)
            db.flush()
            db.add(RunDeck(run_id=run.id, deck_version_id=deck["version_id"], slot=1, name="Storm"))
            db.add(
                Card(
                    oracle_id="n",
                    scryfall_id="n",
                    name="Negate",
                    lookup_name="negate",
                    color_identity=["U"],
                    type_line="Instant",
                    cmc=2,
                    legalities={},
                )
            )
            for name, drawn, cast in [
                ("Dark Deal", 15, 1),
                ("Grapeshot", 15, 9),
                ("Negate", 15, 0),
                ("Windfall", 15, 0),  # already listed as one Forge can't play
                ("Birgi, God of Storytelling", 12, 2),  # card stats use the front face
                ("Not In Deck", 20, 0),  # taken out of the deck since
            ]:
                db.add(
                    CardGameStat(
                        run_id=run.id,
                        deck_slot=1,
                        card_name=name,
                        games_drawn=drawn,
                        games_cast=cast,
                        wins_when_drawn=0,
                        wins_when_cast=0,
                    )
                )
            # the other deck in the run, slot 0, is not this one
            db.add(
                CardGameStat(
                    run_id=run.id,
                    deck_slot=0,
                    card_name="Grapeshot",
                    games_drawn=50,
                    games_cast=0,
                    wins_when_drawn=0,
                    wins_when_cast=0,
                )
            )
            db.commit()
        body = env.client.get(f"/decks/{deck['id']}/ai-blind-spots").json()
        assert body["runs"] == 1
        assert [r["card"] for r in body["rarely_cast"]] == ["Dark Deal"]
        assert body["rarely_cast"][0]["games_cast"] == 1
        assert env.client.get("/decks/999/ai-blind-spots").status_code == 404
    finally:
        forge_ai.unplayable_names.cache_clear()
