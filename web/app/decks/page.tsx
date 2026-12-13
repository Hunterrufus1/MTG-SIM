"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, type DeckSummary, type Parsed } from "@/lib/api";
import { Button, Card, ErrorNote, Field, PageTitle, RequireUser } from "@/components/ui";

function AddDeck({ onSaved }: { onSaved: () => void }) {
  const [mode, setMode] = useState<"paste" | "link">("paste");
  const [text, setText] = useState("");
  const [url, setUrl] = useState("");
  const [name, setName] = useState("");
  const [preview, setPreview] = useState<Parsed | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const body = () => (mode === "paste" ? { text, name: name || undefined } : { url, name: name || undefined });

  async function check() {
    setBusy(true);
    setError(null);
    try {
      setPreview(await api<Parsed>("/decks/parse", { method: "POST", json: body() }));
    } catch (e) {
      setError(e);
      setPreview(null);
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await api("/decks", { method: "POST", json: body() });
      setText("");
      setUrl("");
      setName("");
      setPreview(null);
      onSaved();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="space-y-4">
      <h2 className="text-lg font-semibold">Add a deck</h2>
      <div role="tablist" className="flex gap-2">
        {(["paste", "link"] as const).map((m) => (
          <button
            key={m}
            role="tab"
            aria-selected={mode === m}
            onClick={() => {
              setMode(m);
              setPreview(null);
            }}
            className={`min-h-[44px] rounded-md px-3 text-sm ${mode === m ? "bg-surface-2 font-semibold" : "text-ink-2"}`}
          >
            {m === "paste" ? "Paste a list" : "Import a link"}
          </button>
        ))}
      </div>
      <Field label="Name (optional)">
        <input value={name} onChange={(e) => setName(e.target.value)} maxLength={200} />
      </Field>
      {mode === "paste" ? (
        <Field
          label="Decklist"
          hint="One card per line, like “1 Sol Ring”. Put commanders under a “Commander” heading."
        >
          <textarea rows={10} value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} />
        </Field>
      ) : (
        <Field label="Moxfield or Archidekt link" hint="If the site refuses, paste the list instead.">
          <input
            type="url"
            placeholder="https://moxfield.com/decks/…"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
        </Field>
      )}
      <ErrorNote error={error} />
      {preview && (
        <div className="rounded-md bg-surface-2 p-3 text-sm">
          <p>
            <strong>{preview.name}</strong>: {preview.card_count} cards, commander{" "}
            {preview.commanders.join(" + ") || "missing"}
          </p>
          {preview.errors.length > 0 && (
            <ul className="mt-2 list-disc pl-5 text-critical">
              {preview.errors.map((e) => (
                <li key={e}>{e}</li>
              ))}
            </ul>
          )}
          {(preview.renamed_cards?.length ?? 0) > 0 && (
            <p className="mt-2 text-ink-2">
              Renamed printings, saved under their card names:{" "}
              {preview.renamed_cards!.map((r) => `${r.from} → ${r.to}`).join(", ")}
            </p>
          )}
          {preview.unknown_cards.length > 0 && (
            <p className="mt-2 text-critical">Unknown cards: {preview.unknown_cards.join(", ")}</p>
          )}
          {!preview.cards_checked && (
            <p className="mt-2 text-muted">Card names aren&apos;t checked yet (no card data on the server).</p>
          )}
        </div>
      )}
      <div className="flex flex-wrap gap-3">
        <Button variant="secondary" onClick={check} disabled={busy || (mode === "paste" ? !text : !url)}>
          Check
        </Button>
        <Button onClick={save} disabled={busy || (mode === "paste" ? !text : !url)}>
          Save deck
        </Button>
      </div>
    </Card>
  );
}

function DeckList() {
  const [decks, setDecks] = useState<DeckSummary[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const load = useCallback(() => {
    api<DeckSummary[]>("/decks").then(setDecks).catch(setError);
  }, []);
  useEffect(load, [load]);

  async function remove(d: DeckSummary) {
    if (!confirm(`Delete “${d.name}”? Runs that used it keep their reports. This can't be undone.`)) return;
    setError(null);
    try {
      await api(`/decks/${d.id}`, { method: "DELETE" });
      setDecks((ds) => ds?.filter((x) => x.id !== d.id) ?? null);
    } catch (e) {
      setError(e);
    }
  }

  return (
    <div className="space-y-5">
      <Card>
        <h2 className="mb-3 text-lg font-semibold">Your decks</h2>
        <ErrorNote error={error} />
        {decks === null ? (
          <p className="text-muted">Loading…</p>
        ) : decks.length === 0 ? (
          <p className="text-ink-2">No decks yet. Add one below.</p>
        ) : (
          <ul className="divide-y divide-line">
            {decks.map((d) => (
              <li key={d.id} className="flex items-center gap-2 py-3">
                <span className="flex min-w-0 flex-1 flex-wrap items-baseline justify-between gap-2">
                  <Link href={`/decks/${d.id}`} className="font-medium underline-offset-2 hover:underline">
                    {d.name}
                  </Link>
                  <span className="text-sm text-ink-2">
                    {d.commanders.join(" + ") || "no commander"} ·{" "}
                    <span className={d.card_count === 100 ? "" : "text-critical"}>{d.card_count} cards</span>
                  </span>
                </span>
                <Button
                  variant="danger"
                  className="shrink-0 px-3"
                  onClick={() => remove(d)}
                  aria-label={`Delete deck ${d.name}`}
                >
                  Delete
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <AddDeck onSaved={load} />
    </div>
  );
}

export default function DecksPage() {
  return (
    <>
      <PageTitle>Decks</PageTitle>
      <RequireUser>
        <DeckList />
      </RequireUser>
    </>
  );
}
