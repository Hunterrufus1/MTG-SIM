import json
from pathlib import Path
from typing import Any

from conftest import DECK_TEXT, Env

from app.cards.scryfall import CardIndex, CardInfo
from app.decks.importers import from_archidekt, from_moxfield, source_of

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_without_sign_in(env: Env) -> None:
    r = env.client.post("/decks/parse", json={"text": DECK_TEXT.format(i=1), "name": "Elves"})
    body = r.json()
    assert r.status_code == 200
    assert body["commanders"] == ["Cmdr 1"] and body["card_count"] == 100
    assert body["cards_checked"] is False


def test_deck_crud_and_versions(env: Env) -> None:
    c = env.sign_in()
    assert c.get("/decks").status_code == 200
    r = c.post("/decks", json={"text": DECK_TEXT.format(i=1), "name": "Elves"})
    assert r.status_code == 201
    deck = r.json()
    v1 = deck["version_id"]
    assert deck["cards"] == [{"name": "Forest", "qty": 99}]
    r = c.patch(f"/decks/{deck['id']}", json={"text": "Commander\n1 Other\nDeck\n99 Island\n"})
    assert r.json()["version_id"] != v1 and r.json()["commanders"] == ["Other"]
    r = c.patch(f"/decks/{deck['id']}", json={"name": "Renamed"})
    assert r.json()["name"] == "Renamed"
    assert [d["name"] for d in c.get("/decks").json()] == ["Renamed"]
    # another user can't see it
    other = env.sign_in("other@example.com", env.new_client())
    assert other.get(f"/decks/{deck['id']}").status_code == 404
    assert c.delete(f"/decks/{deck['id']}").status_code == 204
    assert c.get("/decks").json() == []


def test_decks_need_sign_in(env: Env) -> None:
    assert env.client.post("/decks", json={"text": DECK_TEXT.format(i=1)}).status_code == 401


def test_validate_without_and_with_card_data(env: Env) -> None:
    c = env.sign_in()
    d = c.post("/decks", json={"text": DECK_TEXT.format(i=1)}).json()
    r = c.post(f"/decks/{d['id']}/validate", json={"format": "4p", "rules": {"preset": "standard"}}).json()
    assert r["ok"] is True and "card data" in r["warnings"][0]
    env.app.state.card_index.set(
        CardIndex(
            [
                CardInfo("Cmdr 1", frozenset({"W"}), "Legendary Creature", (("commander", "legal"),)),
                CardInfo("Forest", frozenset({"G"}), "Basic Land - Forest", (("commander", "legal"),)),
            ]
        )
    )
    r = c.post(f"/decks/{d['id']}/validate", json={"format": "4p"}).json()
    assert r["ok"] is False and any("colour identity" in e for e in r["errors"])
    r = c.post(
        f"/decks/{d['id']}/validate",
        json={"format": "4p", "rules": {"preset": "custom", "color_identity_check": False}},
    ).json()
    assert r["ok"] is True


def test_pods(env: Env) -> None:
    c = env.sign_in()
    ids = [
        c.post("/decks", json={"text": DECK_TEXT.format(i=i), "name": f"D{i}"}).json()["id"] for i in range(4)
    ]
    assert c.post("/pods", json={"name": "bad", "deck_ids": ids[:3]}).status_code == 422
    pod = c.post("/pods", json={"name": "Friday", "deck_ids": ids}).json()
    assert pod["format"] == "4p" and [d["deck_id"] for d in pod["decks"]] == ids
    assert c.get(f"/pods/{pod['id']}").json()["name"] == "Friday"
    # a deck in a pod can't be deleted
    assert c.delete(f"/decks/{ids[0]}").status_code == 409
    assert c.delete(f"/pods/{pod['id']}").status_code == 204


def test_import_link_routes(env: Env) -> None:
    class FakeHttp:
        def get(self, url: str) -> Any:
            class R:
                status_code = 200

                def json(self) -> Any:
                    return json.loads((FIXTURES / "moxfield-deck.json").read_text())

            assert url == "https://api2.moxfield.com/v3/decks/all/abc123"
            return R()

    env.http = FakeHttp()
    r = env.client.post("/decks/parse", json={"url": "https://moxfield.com/decks/abc123"})
    assert r.status_code == 200 and r.json()["commanders"] == ["Atraxa, Praetors' Voice"]
    assert env.client.post("/decks/parse", json={"url": "https://example.com/deck/1"}).status_code == 422


def test_source_of() -> None:
    assert source_of("https://www.moxfield.com/decks/AbC-12_x") == ("moxfield", "AbC-12_x")
    assert source_of("https://archidekt.com/decks/123456/my_deck") == ("archidekt", "123456")
    assert source_of("https://tappedout.net/mtg-decks/x/") is None


def test_from_moxfield() -> None:
    d = from_moxfield(json.loads((FIXTURES / "moxfield-deck.json").read_text()))
    assert d.name == "Superfriends"
    assert d.commanders == ["Atraxa, Praetors' Voice"]
    assert {c.name: c.qty for c in d.cards} == {"Sol Ring": 1, "Forest": 98}
    assert d.card_count == 100


def test_from_archidekt() -> None:
    d = from_archidekt(json.loads((FIXTURES / "archidekt-deck.json").read_text()))
    assert d.commanders == ["Krenko, Mob Boss"]
    # Maybeboard and a category excluded from the deck are left out
    assert {c.name: c.qty for c in d.cards} == {"Goblin Matron": 1, "Mountain": 98}
    assert d.card_count == 100


def test_renamed_printings_become_oracle_names(env: Env) -> None:
    """A Secret Lair rename resolves to the oracle card before the deck is shown or saved (KI-F13)."""
    env.app.state.card_index.set(
        CardIndex(
            [
                CardInfo("Greymond, Avacyn's Stalwart", frozenset({"W"}), "Legendary Creature"),
                CardInfo("Forest", frozenset({"G"}), "Basic Land - Forest"),
                CardInfo("Sol Ring", frozenset(), "Artifact"),
            ],
            aliases={"Rick, Steadfast Leader": "Greymond, Avacyn's Stalwart", "Ring of Power": "Sol Ring"},
        )
    )
    text = "Commander\n1 Rick, Steadfast Leader (SLD) 1150\nDeck\n1 ring of power\n98 Forest\n"
    body = env.client.post("/decks/parse", json={"text": text}).json()
    assert body["commanders"] == ["Greymond, Avacyn's Stalwart"]
    assert {c["name"] for c in body["cards"]} == {"Sol Ring", "Forest"}
    assert body["unknown_cards"] == []
    assert body["renamed_cards"] == [
        {"from": "Rick, Steadfast Leader", "to": "Greymond, Avacyn's Stalwart"},
        {"from": "ring of power", "to": "Sol Ring"},
    ]
    c = env.sign_in()
    saved = c.post("/decks", json={"text": text}).json()
    assert saved["commanders"] == ["Greymond, Avacyn's Stalwart"]
    assert {x["name"] for x in saved["cards"]} == {"Sol Ring", "Forest"}
    edited = c.patch(f"/decks/{saved['id']}", json={"text": text}).json()
    assert edited["renamed_cards"][0]["to"] == "Greymond, Avacyn's Stalwart"
