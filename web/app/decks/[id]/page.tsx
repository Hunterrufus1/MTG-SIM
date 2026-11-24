"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type DeckSummary } from "@/lib/api";
import { ARCHETYPES, archetypeLabel, planText } from "@/lib/archetypes";
import { Button, Card, ErrorNote, Field, PageTitle, RequireUser } from "@/components/ui";

type Validation = { ok: boolean; errors: string[]; warnings: string[] };

function toText(d: DeckSummary): string {
  const cmd = d.commanders.map((c) => `1 ${c}`).join("\n");
  const cards = (d.cards ?? []).map((c) => `${c.qty} ${c.name}`).join("\n");
  return `Commander\n${cmd}\n\nDeck\n${cards}\n`;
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
    if (!confirm("Delete this deck? This can't be undone.")) return;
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
      </Card>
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

export default function DeckPage() {
  const { id } = useParams<{ id: string }>();
  return (
    <RequireUser>
      <DeckEditor id={id} />
    </RequireUser>
  );
}
