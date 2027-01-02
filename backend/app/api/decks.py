"""Decks: parse pasted text or an import link, save, edit (each edit is a new version), validate. Pods too."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import DB, Cards, CurrentUser, http_client
from app.cards.scryfall import CardIndex
from app.decks.importers import ImportError_, fetch_deck
from app.decks.parser import ParsedDeck, parse_decklist
from app.decks.plan import (
    MAX_COMBO_CARDS,
    MAX_COMBOS,
    MAX_THEMES,
    MIN_COMBO_CARDS,
    OPPOSITE_TAGS,
    Archetype,
    Tag,
    Theme,
)
from app.decks.validate import Validation, use_oracle_names, validate_deck
from app.models import Deck, DeckCard, DeckVersion, Pod, PodDeck, RunDeck, User
from app.models.base import utcnow
from app.runs.rules import Rules, custom, preset

router = APIRouter(tags=["decks"])


class RulesIn(BaseModel):
    preset: str = "standard"
    starting_life: int | None = None
    commander_damage: int | None = None
    banned_list: str | None = None
    first_mulligan_free: bool | None = None
    turn_cap: int | None = None
    color_identity_check: bool | None = None


def rules_from(body: RulesIn, fmt: str) -> Rules:
    base = "standard" if body.preset == "custom" else body.preset
    try:
        r = preset(base, "4p" if fmt == "4p" else "1v1")
        changes = {
            k: v
            for k, v in body.model_dump(exclude={"preset"}).items()
            if v is not None and getattr(r, k) != v
        }
        return custom(r, **changes) if changes or body.preset == "custom" else r
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


def check_deck(deck: ParsedDeck, cards: CardIndex | None, rules: Rules) -> Validation:
    if cards is not None:
        return validate_deck(deck, cards, rules.banned_list, rules.color_identity_check)
    v = Validation(errors=list(deck.errors))
    if deck.card_count != 100:
        v.errors.append(f"deck has {deck.card_count} cards including commanders; it needs 100")
    v.warnings.append("card data isn't loaded on this server, so names, bans and colours weren't checked")
    return v


class ParseIn(BaseModel):
    text: str | None = Field(default=None, max_length=50_000)
    url: str | None = Field(default=None, max_length=500)
    name: str | None = Field(default=None, max_length=200)


def _parse(body: ParseIn, http: Any) -> tuple[ParsedDeck, str | None]:
    if body.url:
        try:
            deck = fetch_deck(body.url, http)
        except ImportError_ as e:
            raise HTTPException(422, str(e)) from e
        if body.name:
            deck.name = body.name
        return deck, body.url.strip()
    if body.text:
        return parse_decklist(body.text, name=body.name or "Deck"), None
    raise HTTPException(422, "paste a decklist or give a Moxfield or Archidekt link")


def _oracle_names(deck: ParsedDeck, cards: CardIndex | None) -> list[dict[str, str]]:
    """Secret Lair-style renames become oracle names before the deck is shown or saved."""
    if cards is None:
        return []
    return [{"from": a, "to": b} for a, b in use_oracle_names(deck, cards)]


def snapshot(deck: ParsedDeck) -> dict[str, Any]:
    return deck.to_bridge()


def parsed_out(deck: ParsedDeck, cards: CardIndex | None) -> dict[str, Any]:
    renamed = _oracle_names(deck, cards)
    snap = snapshot(deck)
    unknown: list[str] = []
    if cards is not None:
        names = list(deck.commanders) + [c["name"] for c in snap["cards"]]
        unknown = sorted({n for n in names if cards.get(n) is None})
    return {
        **snap,
        "card_count": deck.card_count,
        "errors": deck.errors,
        "unknown_cards": unknown,
        "renamed_cards": renamed,
        "cards_checked": cards is not None,
    }


@router.post("/decks/parse")
def parse(body: ParseIn, cards: Cards, http: Annotated[Any, Depends(http_client)]) -> dict[str, Any]:
    deck, _ = _parse(body, http)
    return parsed_out(deck, cards)


def deck_out(d: Deck, full: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": d.id,
        "name": d.name,
        "commanders": d.commanders,
        "source_url": d.source_url,
        "card_count": len(d.commanders) + sum(c.quantity for c in d.cards),
        "version_id": d.versions[-1].id if d.versions else None,
        "updated_at": d.updated_at.isoformat(),
        "archetype_override": (d.hints or {}).get("archetype"),
        "hints": deck_hints(d.hints),
    }
    if full:
        out["cards"] = [{"name": c.card_name, "qty": c.quantity} for c in d.cards]
    return out


def deck_hints(hints: dict[str, Any] | None) -> dict[str, Any]:
    """The themes, card tags and combos of a deck's hints (the archetype is reported on its own)."""
    h = hints or {}
    return {
        "themes": list(h.get("themes", [])),
        "cards": dict(h.get("cards", {})),
        "combos": [list(c) for c in h.get("combos", [])],
    }


def _set_cards(db: Session, d: Deck, deck: ParsedDeck) -> None:
    d.commanders = list(deck.commanders)
    d.cards.clear()
    snap = snapshot(deck)
    for c in snap["cards"]:
        d.cards.append(DeckCard(card_name=c["name"], quantity=c["qty"]))
    d.versions.append(DeckVersion(snapshot={**snap, "name": d.name}))
    d.updated_at = utcnow()


def own_deck(db: Session, user: User, deck_id: int) -> Deck:
    d = db.get(Deck, deck_id)
    if d is None or d.user_id != user.id or d.deleted_at is not None:
        raise HTTPException(404, "no such deck")
    return d


class DeckIn(ParseIn):
    pass


@router.post("/decks", status_code=201)
def create_deck(
    body: DeckIn, db: DB, user: CurrentUser, cards: Cards, http: Annotated[Any, Depends(http_client)]
) -> dict[str, Any]:
    deck, url = _parse(body, http)
    renamed = _oracle_names(deck, cards)
    d = Deck(user_id=user.id, name=(body.name or deck.name)[:200], source_url=url)
    db.add(d)
    _set_cards(db, d, deck)
    db.commit()
    return {**deck_out(d, full=True), "errors": deck.errors, "renamed_cards": renamed}


@router.get("/decks")
def list_decks(db: DB, user: CurrentUser) -> list[dict[str, Any]]:
    decks = db.scalars(
        select(Deck)
        .where(Deck.user_id == user.id, Deck.deleted_at.is_(None))
        .order_by(Deck.updated_at.desc())
    ).all()
    return [deck_out(d) for d in decks]


@router.get("/decks/{deck_id}")
def get_deck(deck_id: int, db: DB, user: CurrentUser) -> dict[str, Any]:
    d = own_deck(db, user, deck_id)
    return {**deck_out(d, full=True), "forge_plan": forge_plan(db, d)}


def forge_plan(db: Session, d: Deck) -> dict[str, Any] | None:
    """How Forge read the deck's latest version in its most recent run, when Forge chose the type itself."""
    if not d.versions:
        return None
    rows = db.scalars(
        select(RunDeck)
        .where(RunDeck.deck_version_id == d.versions[-1].id, RunDeck.plan.is_not(None))
        .order_by(RunDeck.id.desc())
        .limit(20)
    ).all()
    return next((dict(rd.plan) for rd in rows if rd.plan and not rd.plan.get("forced")), None)


class HintsIn(BaseModel):
    themes: list[Theme] = Field(default_factory=list, max_length=MAX_THEMES)
    cards: dict[str, list[Tag]] = Field(default_factory=dict, max_length=200)
    # each combo is the names of the cards that make it (MIN_COMBO_CARDS to MAX_COMBO_CARDS)
    combos: list[list[str]] = Field(default_factory=list, max_length=MAX_COMBOS)


def clean_combos(combos: list[list[str]], in_deck: set[str]) -> list[list[str]]:
    """The combos as saved: each card once, in the order given; a combo listed twice (in any order) once.
    Raises 422 for a combo of the wrong size or with a card that isn't in the deck."""
    out: list[list[str]] = []
    seen: set[frozenset[str]] = set()
    for combo in combos:
        cards = list(dict.fromkeys(n.strip() for n in combo if n.strip()))
        if not MIN_COMBO_CARDS <= len(cards) <= MAX_COMBO_CARDS:
            raise HTTPException(422, f"a combo is {MIN_COMBO_CARDS} to {MAX_COMBO_CARDS} different cards")
        unknown = sorted(n for n in cards if n not in in_deck)
        if unknown:
            raise HTTPException(422, f"not in this deck: {', '.join(unknown)}")
        if frozenset(cards) not in seen:
            seen.add(frozenset(cards))
            out.append(cards)
    return out


class DeckPatch(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    text: str | None = Field(default=None, max_length=50_000)
    # force the deck type Forge plays it as; "" goes back to letting Forge work it out
    archetype: Archetype | Literal[""] | None = None
    # themes, card tags and combos; replaces the deck's earlier ones
    hints: HintsIn | None = None


@router.patch("/decks/{deck_id}")
def update_deck(deck_id: int, body: DeckPatch, db: DB, user: CurrentUser, cards: Cards) -> dict[str, Any]:
    d = own_deck(db, user, deck_id)
    errors: list[str] = []
    renamed: list[dict[str, str]] = []
    if body.name:
        d.name = body.name
    if body.hints is not None:
        in_deck = set(d.commanders) | {c.card_name for c in d.cards}
        unknown = sorted(n for n in body.hints.cards if n not in in_deck)
        if unknown:
            raise HTTPException(422, f"not in this deck: {', '.join(unknown)}")
        for one, other, words in OPPOSITE_TAGS:
            both = sorted(n for n, tags in body.hints.cards.items() if {one, other} <= set(tags))
            if both:
                raise HTTPException(422, f"tagged both {words}: {', '.join(both)}")
        tagged = {n: sorted(set(tags)) for n, tags in body.hints.cards.items() if tags}
        themes = list(dict.fromkeys(body.hints.themes))
        combos = clean_combos(body.hints.combos, in_deck)
        d.hints = {
            **{k: v for k, v in (d.hints or {}).items() if k not in ("themes", "cards", "combos")},
            **({"themes": themes} if themes else {}),
            **({"cards": tagged} if tagged else {}),
            **({"combos": combos} if combos else {}),
        }
        d.updated_at = utcnow()
    if body.archetype is not None:
        hints = {k: v for k, v in (d.hints or {}).items() if k != "archetype"}
        if body.archetype:
            hints["archetype"] = body.archetype
        d.hints = hints
        d.updated_at = utcnow()
    if body.text is not None:
        deck = parse_decklist(body.text, name=d.name)
        errors = deck.errors
        renamed = _oracle_names(deck, cards)
        _set_cards(db, d, deck)
    elif body.name and d.versions:
        # a rename alone keeps the cards; record it so new runs show the new name
        d.versions.append(DeckVersion(snapshot={**d.versions[-1].snapshot, "name": d.name}))
        d.updated_at = utcnow()
    db.commit()
    return {**deck_out(d, full=True), "errors": errors, "renamed_cards": renamed}


@router.delete("/decks/{deck_id}", status_code=204)
def delete_deck(deck_id: int, db: DB, user: CurrentUser) -> None:
    d = own_deck(db, user, deck_id)
    used = db.scalar(
        select(PodDeck.id)
        .join(DeckVersion, PodDeck.deck_version_id == DeckVersion.id)
        .where(DeckVersion.deck_id == d.id)
    )
    if used is not None:
        raise HTTPException(409, "this deck is in a saved pod; remove it from the pod first")
    from app.models import RunDeck

    in_run = db.scalar(
        select(RunDeck.id)
        .join(DeckVersion, RunDeck.deck_version_id == DeckVersion.id)
        .where(DeckVersion.deck_id == d.id)
    )
    if in_run is not None:
        # keep the versions the runs used so their reports still show the deck; hide the deck itself
        d.deleted_at = utcnow()
    else:
        db.delete(d)
    db.commit()


class ValidateIn(BaseModel):
    format: str = "4p"
    rules: RulesIn = RulesIn()


@router.post("/decks/{deck_id}/validate")
def validate(deck_id: int, body: ValidateIn, db: DB, user: CurrentUser, cards: Cards) -> dict[str, Any]:
    d = own_deck(db, user, deck_id)
    from app.runs.store import deck_from_snapshot

    v = check_deck(deck_from_snapshot(d.versions[-1].snapshot), cards, rules_from(body.rules, body.format))
    return {"ok": v.ok, "errors": v.errors, "warnings": v.warnings}


@router.get("/decks/{deck_id}/ai-blind-spots")
def ai_blind_spots(deck_id: int, db: DB, user: CurrentUser) -> dict[str, Any]:
    """Cards in the deck that Forge's AI can't play, and cards it rarely cast in the deck's past runs."""
    from app.cards.forge_ai import front_face, unplayable_in, unplayable_names
    from app.models import Card, CardGameStat
    from app.stats.blindspots import rarely_cast, total

    d = own_deck(db, user, deck_id)
    names = [*d.commanders, *(c.card_name for c in d.cards)]
    unplayable = unplayable_in(names, unplayable_names())
    # card stats name a two-faced card by its front face (KI-33): map back to the deck's name
    in_deck = {n: n for n in names} | {front_face(n): n for n in names}
    version_ids = [v.id for v in d.versions]
    slots = (
        db.execute(select(RunDeck.run_id, RunDeck.slot).where(RunDeck.deck_version_id.in_(version_ids))).all()
        if version_ids
        else []
    )
    rows: list[tuple[str, int, int]] = []
    for run_id, slot in slots:
        for s in db.scalars(
            select(CardGameStat).where(CardGameStat.run_id == run_id, CardGameStat.deck_slot == slot)
        ):
            if s.card_name in in_deck:
                rows.append((in_deck[s.card_name], s.games_drawn, s.games_cast))
    cards = total(rows)
    types = (
        {c.name: c.type_line for c in db.scalars(select(Card).where(Card.name.in_([c.card for c in cards])))}
        if cards
        else {}
    )
    return {
        "unplayable": unplayable,
        "rarely_cast": rarely_cast(cards, skip=unplayable, type_lines=types),
        "runs": len({run_id for run_id, _ in slots}),
    }


# ---- pods ----


class PodIn(BaseModel):
    name: str = Field(max_length=200)
    deck_ids: list[int]


def pod_out(db: Session, p: Pod) -> dict[str, Any]:
    decks = []
    for pd in p.decks:
        dv = db.get(DeckVersion, pd.deck_version_id)
        decks.append(
            {
                "slot": pd.slot,
                "deck_version_id": pd.deck_version_id,
                "deck_id": dv.deck_id if dv else None,
                "name": dv.snapshot.get("name") if dv else None,
            }
        )
    return {"id": p.id, "name": p.name, "format": p.format, "decks": decks}


@router.post("/pods", status_code=201)
def create_pod(body: PodIn, db: DB, user: CurrentUser) -> dict[str, Any]:
    if len(body.deck_ids) not in (2, 4):
        raise HTTPException(422, "a pod has 2 or 4 decks")
    p = Pod(user_id=user.id, name=body.name, format="4p" if len(body.deck_ids) == 4 else "1v1")
    for slot, did in enumerate(body.deck_ids):
        d = own_deck(db, user, did)
        p.decks.append(PodDeck(deck_version_id=d.versions[-1].id, slot=slot))
    db.add(p)
    db.commit()
    return pod_out(db, p)


@router.get("/pods")
def list_pods(db: DB, user: CurrentUser) -> list[dict[str, Any]]:
    pods = db.scalars(select(Pod).where(Pod.user_id == user.id).order_by(Pod.created_at.desc())).all()
    return [pod_out(db, p) for p in pods]


def own_pod(db: Session, user: User, pod_id: int) -> Pod:
    p = db.get(Pod, pod_id)
    if p is None or p.user_id != user.id:
        raise HTTPException(404, "no such pod")
    return p


@router.get("/pods/{pod_id}")
def get_pod(pod_id: int, db: DB, user: CurrentUser) -> dict[str, Any]:
    return pod_out(db, own_pod(db, user, pod_id))


@router.delete("/pods/{pod_id}", status_code=204)
def delete_pod(pod_id: int, db: DB, user: CurrentUser) -> None:
    db.delete(own_pod(db, user, pod_id))
    db.commit()
