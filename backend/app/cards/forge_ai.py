"""Cards Forge's AI can't play: card scripts marked ``AI:RemoveDeck:All``.

Forge marks a card script that way when its AI has no sensible way to play the card (Windfall, Past in
Flames). Without look-ahead Forge's AI never casts such a card, so a deck full of them looks weaker in
the simulator than it is. The deck page lists them. Creatures, artifacts and enchantments are left out:
the simulator's AI casts those like other cards (Forge patch 0016, rule ``ai_flagged_permanents``), and so
are Windfall-style wheels and Past in Flames, cast when they pay off (patch 0018, ``ai_flagged_spells``).

Reading Forge's ~34,000 card scripts takes a few seconds, so the result is kept in memory and in a
small file in the data folder, keyed by the scripts folder's size and modification time.
"""

from __future__ import annotations

import json
import os
import zipfile
from collections.abc import Iterable, Iterator
from functools import lru_cache
from pathlib import Path

REMOVE_ALL = "AI:RemoveDeck:All"
CACHE_FILE = "forge-ai-unplayable.json"


def front_face(name: str) -> str:
    """Forge names a two-faced or split card by its front face ("Fire // Ice" -> "Fire")."""
    return name.split(" // ")[0].strip()


PERMANENT_TYPES = ("Creature", "Artifact", "Enchantment", "Planeswalker", "Battle")
# bump when what counts as flagged changes, so cached lists are read again
SCAN_VERSION = 3


def _cast_anyway(types: str) -> bool:
    """A creature, artifact or enchantment (not a land): the AI casts it although the script is flagged."""
    words = types.split()
    return "Land" not in words and any(t in words for t in PERMANENT_TYPES)


# rules text of the flagged instants and sorceries the AI casts by its own rule (Forge patch 0018)
CAST_BY_RULE = (
    "draws cards equal to the greatest number of cards a player discarded",
    "in your graveyard gains flashback",
)


def _cast_by_rule(oracle: str) -> bool:
    text = oracle.lower()
    return any(t in text for t in CAST_BY_RULE)


def _flagged(texts: Iterable[str]) -> Iterator[str]:
    for text in texts:
        if REMOVE_ALL not in text:
            continue
        name = types = oracle = None
        for line in text.splitlines():
            if line.startswith("Name:") and name is None:
                name = line[5:].strip()  # the first name in the script is the front face
            elif line.startswith("Types:") and types is None:
                types = line[6:].strip()
            elif line.startswith("Oracle:") and oracle is None:
                oracle = line[7:].strip()
        if name and not _cast_anyway(types or "") and not _cast_by_rule(oracle or ""):
            yield name


def _read_dir(folder: Path) -> Iterator[str]:
    for root, _dirs, files in os.walk(folder):
        for f in files:
            if f.endswith(".txt"):
                yield Path(root, f).read_text(encoding="utf-8", errors="replace")


def _read_zip(path: Path) -> Iterator[str]:
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            if info.filename.endswith(".txt"):
                yield z.read(info).decode("utf-8", errors="replace")


def scripts_source(assets: Path) -> Path | None:
    """Forge's card scripts under its assets folder: ``res/cardsfolder`` (a folder, or a zip)."""
    folder = assets / "res" / "cardsfolder"
    if folder.is_dir():
        return folder
    zipped = folder / "cardsfolder.zip"
    if zipped.is_file():
        return zipped
    alt = assets / "res" / "cardsfolder.zip"
    return alt if alt.is_file() else None


def scan(source: Path) -> set[str]:
    """Front-face names of every card script marked AI:RemoveDeck:All."""
    texts = _read_zip(source) if source.suffix == ".zip" else _read_dir(source)
    return set(_flagged(texts))


def _stamp(source: Path) -> str:
    st = source.stat()
    if source.is_dir():
        # adding or replacing scripts changes the folder's file count or the newest letter folder
        newest = max((p.stat().st_mtime for p in source.iterdir()), default=st.st_mtime)
        return f"v{SCAN_VERSION}:dir:{sum(1 for _ in source.iterdir())}:{newest}"
    return f"v{SCAN_VERSION}:zip:{st.st_size}:{st.st_mtime}"


def load(assets: Path, cache_dir: Path | None) -> frozenset[str]:
    """The flagged names, from the cache file when it matches the scripts, else read again."""
    source = scripts_source(assets)
    if source is None:
        return frozenset()
    stamp = _stamp(source)
    cache = cache_dir / CACHE_FILE if cache_dir else None
    if cache is not None and cache.is_file():
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
            if data.get("stamp") == stamp:
                return frozenset(data["names"])
        except (OSError, ValueError, KeyError):
            pass
    names = scan(source)
    if cache is not None:
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps({"stamp": stamp, "names": sorted(names)}), encoding="utf-8")
        except OSError:
            pass  # a read-only data folder only costs the next start a re-read
    return frozenset(names)


@lru_cache(maxsize=1)
def unplayable_names() -> frozenset[str]:
    """For the app: Forge's assets from MTGSIM_FORGE_ASSETS, cached in the data folder. Empty without them."""
    assets = os.environ.get("MTGSIM_FORGE_ASSETS")
    if not assets:
        return frozenset()
    from app.config import settings

    return load(Path(assets), settings().home)


def unplayable_in(cards: Iterable[str], flagged: frozenset[str]) -> list[str]:
    """The deck's cards that Forge flags, by full or front-face name, sorted."""
    return sorted({c for c in cards if c in flagged or front_face(c) in flagged})
