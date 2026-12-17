"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api, type DeckSummary } from "@/lib/api";
import {
  ARCHETYPES,
  MAX_COMBOS,
  MAX_COMBO_CARDS,
  MIN_COMBO_CARDS,
  MAX_THEMES,
  OPPOSITE_TAGS,
  TAGS,
  THEMES,
  archetypeLabel,
  comboText,
  planText,
  sameCombo,
  tagLabel,
  type DeckHints,
} from "@/lib/archetypes";
import { Button, Card, ErrorNote, Field, PageTitle } from "@/components/ui";
import { AiBlindSpots } from "@/components/blindspots";

type Validation = { ok: boolean; errors: string[]; warnings: string[] };

function toText(d: DeckSummary): string {
  const cmd = d.commanders.map((c) => `1 ${c}`).join("\n");
  const cards = (d.cards ?? []).map((c) => `${c.qty} ${c.name}`).join("\n");
  return `Commander\n${cmd}\n\nDeck\n${cards}\n`;
}

/** The deck's combos: two cards to start with and as many more as the user adds, picked from the deck's own cards. */
function CombosEditor({
  names,
  combos,
  onChange,
}: {
  names: string[];
  combos: string[][];
  onChange: (combos: string[][]) => void;
}) {
  const [picks, setPicks] = useState<string[]>(Array(MIN_COMBO_CARDS).fill(""));
  const chosen = picks.filter(Boolean);
  const unique = new Set(chosen).size === chosen.length;
  const known = combos.some((c) => sameCombo(c, chosen));
  const full = combos.length >= MAX_COMBOS;
  const canAdd = chosen.length >= MIN_COMBO_CARDS && unique && !known && !full;
  const canGrow = picks.length < MAX_COMBO_CARDS && picks.length < names.length;

  function add() {
    if (!canAdd) return;
    onChange([...combos, chosen]);
    setPicks(Array(MIN_COMBO_CARDS).fill(""));
  }

  return (
    <fieldset className="space-y-2">
      <legend className="text-sm font-semibold">Combos</legend>
      <p className="text-xs text-ink-2">
        Two or more cards that win together: pick two, and add a card for each further piece. Once the other cards are
        in play or in hand and the mana pays for the rest, the AI puts the combo together, then repeats its loop for as
        long as each round gains something. Its tutors look for the last missing card, and it doesn&apos;t discard these
        cards by choice.
      </p>
      <div className="grid gap-2 sm:grid-cols-3">
        {picks.map((p, i) => (
          <div key={i} className="flex min-w-0 items-center gap-1">
            <select
              value={p}
              className="min-w-0 flex-1"
              aria-label={`Combo card ${i + 1}`}
              onChange={(e) => setPicks((all) => all.map((x, j) => (j === i ? e.target.value : x)))}
            >
              <option value="">{`Card ${i + 1}…`}</option>
              {names
                .filter((n) => n === p || !picks.includes(n))
                .map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
            </select>
            {i >= MIN_COMBO_CARDS && (
              <button
                type="button"
                className="min-h-11 min-w-11 shrink-0 rounded-lg text-sm text-ink-2 hover:bg-surface-2"
                aria-label={`Remove combo card ${i + 1}`}
                onClick={() => setPicks((all) => all.filter((_, j) => j !== i))}
              >
                ✕
              </button>
            )}
          </div>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => setPicks((all) => [...all, ""])}
          disabled={!canGrow}
          className="min-h-11 rounded-lg border border-line px-3 text-sm hover:bg-surface-2 disabled:opacity-50"
        >
          Add a card
        </button>
        <button
          type="button"
          onClick={add}
          disabled={!canAdd}
          className="min-h-11 rounded-lg border border-line px-3 text-sm hover:bg-surface-2 disabled:opacity-50"
        >
          Add combo
        </button>
        {known && <span className="text-xs text-ink-2">That combo is already listed.</span>}
        {full && <span className="text-xs text-ink-2">At most {MAX_COMBOS} combos.</span>}
        {picks.length >= MAX_COMBO_CARDS && (
          <span className="text-xs text-ink-2">At most {MAX_COMBO_CARDS} cards in a combo.</span>
        )}
      </div>
      {combos.length > 0 && (
        <ul className="space-y-2">
          {combos.map((combo) => {
            const missing = combo.filter((n) => !names.includes(n));
            return (
              <li
                key={combo.join("|")}
                className="flex items-center justify-between gap-2 rounded-lg border border-line p-3"
              >
                <span className="min-w-0 break-words text-sm">
                  <span className="font-semibold">{comboText(combo)}</span>
                  {missing.length > 0 && (
                    <span className="block text-xs text-ink-2">
                      No longer in the deck: {missing.join(", ")}. Saving drops this combo.
                    </span>
                  )}
                </span>
                <button
                  type="button"
                  className="min-h-11 min-w-11 shrink-0 rounded-lg text-sm text-ink-2 hover:bg-surface-2"
                  aria-label={`Remove the combo ${comboText(combo)}`}
                  onClick={() => onChange(combos.filter((c) => c !== combo))}
                >
                  ✕
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </fieldset>
  );
}

function HintsEditor({ deck, onSaved }: { deck: DeckSummary; onSaved: (h: DeckHints) => void }) {
  const [themes, setThemes] = useState<string[]>(deck.hints?.themes ?? []);
  const [cards, setCards] = useState<Record<string, string[]>>(deck.hints?.cards ?? {});
  const [combos, setCombos] = useState<string[][]>(deck.hints?.combos ?? []);
  const [pick, setPick] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const names = Array.from(new Set([...deck.commanders, ...(deck.cards ?? []).map((c) => c.name)])).sort();
  const tagged = Object.keys(cards).sort();

  function toggleTheme(id: string) {
    setSaved(false);
    setThemes((t) => (t.includes(id) ? t.filter((x) => x !== id) : t.length < MAX_THEMES ? [...t, id] : t));
  }

  function toggleTag(card: string, tag: string) {
    setSaved(false);
    setCards((all) => {
      const now = all[card] ?? [];
      // "Blink this" and "Don't blink" contradict each other: picking one clears the other
      const other = OPPOSITE_TAGS[tag];
      const next = now.includes(tag) ? now.filter((x) => x !== tag) : [...now.filter((x) => x !== other), tag];
      const out = { ...all };
      if (next.length) out[card] = next;
      else delete out[card];
      return out;
    });
  }

  function addCard(card: string) {
    setPick("");
    if (!card || cards[card]) return;
    toggleTag(card, "key");
  }

  async function save() {
    setError(null);
    setSaved(false);
    try {
      // a combo with a card no longer in the deck is dropped: the server only takes the deck's cards
      const kept = combos.filter((c) => c.every((n) => names.includes(n)));
      const d = await api<DeckSummary>(`/decks/${deck.id}`, {
        method: "PATCH",
        json: { hints: { themes, cards, combos: kept } },
      });
      const h = d.hints ?? { themes: [], cards: {}, combos: [] };
      setCombos(h.combos ?? []);
      onSaved(h);
      setSaved(true);
    } catch (e) {
      setError(e);
    }
  }

  return (
    <div className="space-y-4 border-t border-line pt-4">
      <fieldset className="space-y-2">
        <legend className="text-sm font-semibold">Themes (pick up to {MAX_THEMES})</legend>
        <p className="text-xs text-ink-2">
          The AI casts cards that fit a theme sooner. With deep AI on, it also judges the board by these themes.
        </p>
        <div className="grid gap-2 sm:grid-cols-2">
          {THEMES.map((t) => {
            const on = themes.includes(t.id);
            const full = !on && themes.length >= MAX_THEMES;
            return (
              <label
                key={t.id}
                className={`flex min-h-11 items-center gap-3 rounded-lg border px-3 py-2 text-sm ${
                  on ? "border-accent bg-surface-2" : "border-line"
                } ${full ? "opacity-50" : "cursor-pointer"}`}
              >
                <input type="checkbox" checked={on} disabled={full} onChange={() => toggleTheme(t.id)} />
                <span>
                  <span className="font-semibold">{t.label}</span> <span className="text-ink-2">{t.text}</span>
                </span>
              </label>
            );
          })}
        </div>
      </fieldset>
      <div className="space-y-2">
        <Field label="Tag a card" hint="Tell the AI which cards matter. A new card starts as a key card.">
          <select value={pick} onChange={(e) => addCard(e.target.value)} aria-label="Tag a card">
            <option value="">Choose a card…</option>
            {names
              .filter((n) => !cards[n])
              .map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
          </select>
        </Field>
        <ul className="text-xs text-ink-2">
          {TAGS.map((t) => (
            <li key={t.id}>
              <span className="font-semibold text-ink">{t.label}</span> {t.text}
            </li>
          ))}
        </ul>
        {tagged.length > 0 && (
          <ul className="space-y-2">
            {tagged.map((card) => (
              <li key={card} className="rounded-lg border border-line p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="min-w-0 break-words text-sm font-semibold">{card}</span>
                  <button
                    type="button"
                    className="min-h-11 min-w-11 shrink-0 rounded-lg text-sm text-ink-2 hover:bg-surface-2"
                    aria-label={`Remove tags from ${card}`}
                    onClick={() => {
                      setSaved(false);
                      setCards((all) => Object.fromEntries(Object.entries(all).filter(([k]) => k !== card)));
                    }}
                  >
                    ✕
                  </button>
                </div>
                <div className="mt-1 flex flex-wrap gap-2">
                  {TAGS.map((t) => {
                    const on = cards[card].includes(t.id);
                    return (
                      <button
                        key={t.id}
                        type="button"
                        aria-pressed={on}
                        onClick={() => toggleTag(card, t.id)}
                        className={`min-h-11 rounded-full border px-3 text-sm ${
                          on ? "border-accent bg-accent text-accent-ink" : "border-line hover:bg-surface-2"
                        }`}
                      >
                        {tagLabel(t.id)}
                      </button>
                    );
                  })}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
      <CombosEditor
        names={names}
        combos={combos}
        onChange={(c) => {
          setSaved(false);
          setCombos(c);
        }}
      />
      <ErrorNote error={error} />
      {saved && (
        <p role="status" className="text-sm text-good">
          ✓ Hints saved. Runs started afterwards use them.
        </p>
      )}
      <Button onClick={save}>Save hints</Button>
    </div>
  );
}

function DeckEditor({ id }: { id: string }) {
  const router = useRouter();
  const [deck, setDeck] = useState<DeckSummary | null>(null);
  const [name, setName] = useState("");
  const [text, setText] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const [check, setCheck] = useState<Validation | null>(null);
  const [preset, setPreset] = useState("standard");
  const [format, setFormat] = useState<"4p" | "1v1">("4p");
  const [typeSaved, setTypeSaved] = useState(false);

  useEffect(() => {
    api<DeckSummary>(`/decks/${id}`)
      .then((d) => {
        setDeck(d);
        setName(d.name);
        setText(toText(d));
      })
      .catch(setError);
  }, [id]);

  async function save() {
    setError(null);
    setSaved(false);
    try {
      const d = await api<DeckSummary>(`/decks/${id}`, { method: "PATCH", json: { name, text } });
      setDeck(d);
      setSaved(true);
    } catch (e) {
      setError(e);
    }
  }

  async function setArchetype(archetype: string) {
    setError(null);
    setTypeSaved(false);
    try {
      const d = await api<DeckSummary>(`/decks/${id}`, { method: "PATCH", json: { archetype } });
      setDeck({ ...deck!, archetype_override: d.archetype_override });
      setTypeSaved(true);
    } catch (e) {
      setError(e);
    }
  }

  async function validate() {
    setError(null);
    try {
      setCheck(await api<Validation>(`/decks/${id}/validate`, { method: "POST", json: { format, rules: { preset } } }));
    } catch (e) {
      setError(e);
    }
  }

  async function remove() {
    if (!confirm("Delete this deck? Runs that used it keep their reports. This can't be undone.")) return;
    try {
      await api(`/decks/${id}`, { method: "DELETE" });
      router.push("/decks");
    } catch (e) {
      setError(e);
    }
  }

  if (!deck) return error ? <ErrorNote error={error} /> : <p className="text-muted">Loading…</p>;
  return (
    <div className="space-y-5">
      <PageTitle sub={`${deck.commanders.join(" + ")} · ${deck.card_count} cards`}>{deck.name}</PageTitle>
      <Card className="space-y-4">
        <Field label="Name">
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={200} />
        </Field>
        <Field label="Decklist" hint="Saving makes a new version. Old runs keep the version they used.">
          <textarea rows={16} value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} />
        </Field>
        <ErrorNote error={error} />
        {saved && (
          <p role="status" className="text-sm text-good">
            ✓ Saved
          </p>
        )}
        <div className="flex flex-wrap gap-3">
          <Button onClick={save}>Save</Button>
          <Button variant="danger" onClick={remove}>
            Delete deck
          </Button>
        </div>
      </Card>
      <Card className="space-y-4">
        <h2 className="text-lg font-semibold">How the AI plays it</h2>
        <p className="text-sm">
          {deck.forge_plan ? (
            <>
              The AI reads this deck as <strong>{planText(deck.forge_plan)}</strong>, from its last run.
            </>
          ) : (
            "The AI works out what kind of deck this is when it plays it. Run the deck once to see what it decided."
          )}
        </p>
        <Field
          label="Deck type"
          hint="Change this only if the AI misreads your deck. It changes how the AI mulligans and which cards it builds around. Runs started afterwards use it."
        >
          <select
            value={deck.archetype_override ?? ""}
            onChange={(e) => setArchetype(e.target.value)}
            aria-label="Deck type"
          >
            <option value="">Let the AI decide (recommended)</option>
            {ARCHETYPES.map((a) => (
              <option key={a.id} value={a.id}>
                {a.label}
              </option>
            ))}
          </select>
        </Field>
        <ul className="grid gap-1 text-xs text-ink-2 sm:grid-cols-2">
          {ARCHETYPES.map((a) => (
            <li key={a.id}>
              <span className="font-semibold text-ink">{a.label}</span> {a.text}
            </li>
          ))}
        </ul>
        {typeSaved && (
          <p role="status" className="text-sm text-good">
            ✓ Saved.{" "}
            {deck.archetype_override
              ? `New runs play it as ${archetypeLabel(deck.archetype_override)}.`
              : "New runs let the AI decide."}
          </p>
        )}
        <HintsEditor deck={deck} onSaved={(hints) => setDeck({ ...deck, hints })} />
      </Card>
      <AiBlindSpots deckId={deck.id} version={deck.version_id ?? 0} />
      <Card className="space-y-4">
        <h2 className="text-lg font-semibold">Check against rules</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Rules">
            <select value={preset} onChange={(e) => setPreset(e.target.value)}>
              <option value="standard">Standard Commander</option>
              <option value="duel">Duel Commander</option>
            </select>
          </Field>
          <Field label="Format">
            <select value={format} onChange={(e) => setFormat(e.target.value as "4p" | "1v1")}>
              <option value="4p">4 players</option>
              <option value="1v1">1v1</option>
            </select>
          </Field>
        </div>
        <Button variant="secondary" onClick={validate}>
          Check deck
        </Button>
        {check && (
          <div className="text-sm">
            <p className={check.ok ? "text-good" : "text-critical"}>
              {check.ok ? "✓ Passes these rules" : `✕ ${check.errors.length} problem(s)`}
            </p>
            <ul className="mt-2 list-disc pl-5">
              {check.errors.map((e) => (
                <li key={e} className="text-critical">
                  {e}
                </li>
              ))}
              {check.warnings.map((w) => (
                <li key={w} className="text-ink-2">
                  {w}
                </li>
              ))}
            </ul>
          </div>
        )}
      </Card>
    </div>
  );
}

function Inner() {
  const id = useSearchParams().get("id") ?? "";
  return <DeckEditor key={id} id={id} />;
}

export default function DeckPage() {
  return (
    <Suspense>
      <Inner />
    </Suspense>
  );
}
