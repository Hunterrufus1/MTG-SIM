"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type DeckSummary } from "@/lib/api";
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
