"use client";

import { useState } from "react";
import { api, type AppStatus } from "@/lib/api";
import { UpdateNote, useAppStatus } from "@/components/appstatus";
import { Button, Card, ErrorNote, Field, PageTitle } from "@/components/ui";

export default function SettingsPage() {
  const { status, refresh } = useAppStatus();
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const [closing, setClosing] = useState(false);

  if (!status) return <p className="text-muted">Loading…</p>;
  const s: AppStatus = status;

  async function setEngines(n: number | null) {
    setError(null);
    setSaved(false);
    try {
      await api("/app/settings", { method: "PUT", json: { engines: n } });
      await refresh();
      setSaved(true);
    } catch (e) {
      setError(e);
    }
  }

  async function setAutoUpdate(on: boolean) {
    setError(null);
    try {
      await api("/app/settings", { method: "PUT", json: { auto_update: on } });
      await refresh();
    } catch (e) {
      setError(e);
    }
  }

  async function checkForUpdate() {
    setError(null);
    try {
      await api("/app/update/check", { method: "POST" });
      await refresh();
    } catch (e) {
      setError(e);
    }
  }

  async function updateCards() {
    setError(null);
    try {
      await api("/app/cards/update", { method: "POST" });
      await refresh();
    } catch (e) {
      setError(e);
    }
  }

  async function quit() {
    setClosing(true);
    try {
      await api("/app/quit", { method: "POST" });
    } catch (e) {
      setClosing(false);
      setError(e);
    }
  }

  const options = Array.from({ length: Math.max(s.max_engines, s.engines) }, (_, i) => i + 1).filter(
    (n) => n <= Math.max(s.threads, s.engines) || n === s.suggested_engines,
  );
  const memoryNeed = s.engines * 2;
  return (
    <div className="space-y-5">
      <PageTitle sub={`mtg-sim ${s.version}`}>Settings</PageTitle>
      <ErrorNote error={error} />

      <Card className="space-y-3">
        <h2 className="text-lg font-semibold">Games at once</h2>
        <p className="text-sm text-ink-2">
          Each game runs in its own copy of the Forge engine, which uses about 1.5 to 2 GB of memory. More at once
          finishes runs sooner, up to one per processor core. Past that every game slows down and the whole run takes
          longer. This computer has {s.cpus} cores
          {s.threads > s.cpus ? ` (${s.threads} threads)` : ""}
          {s.memory_gb ? ` and ${s.memory_gb} GB of memory` : ""}, so we suggest {s.suggested_engines}.
        </p>
        {s.engines_fixed ? (
          <p className="text-sm">Set to {s.engines} by MTGSIM_BRIDGES.</p>
        ) : (
          <Field label="Games played at the same time" hint="Takes effect when the next run starts.">
            <select
              value={s.engines}
              onChange={(e) =>
                setEngines(Number(e.target.value) === s.suggested_engines ? null : Number(e.target.value))
              }
              className="w-full sm:w-64"
            >
              {options.map((n) => (
                <option key={n} value={n}>
                  {n}
                  {n === s.suggested_engines ? " (suggested)" : ""}
                </option>
              ))}
            </select>
          </Field>
        )}
        {s.memory_gb !== null && memoryNeed > s.memory_gb - 2 && (
          <p className="text-sm text-critical">
            {s.engines} games at once may need about {memoryNeed} GB, more than this computer has free. Games can fail
            or the computer can slow down.
          </p>
        )}
        {saved && <p className="text-sm text-good">Saved.</p>}
      </Card>

      <Card className="space-y-3">
        <h2 className="text-lg font-semibold">Card data</h2>
        <p className="text-sm text-ink-2">
          Card names, colour identities and legality come from Scryfall. Update them after a new set comes out or the
          banned list changes.
        </p>
        <p className="text-sm">
          {s.cards.cards ? `${s.cards.cards.toLocaleString()} cards` : "Not downloaded yet"}
          {s.cards.aliases ? `, ${s.cards.aliases.toLocaleString()} renamed printings` : ""}.
        </p>
        {s.cards.syncing && (
          <p className="text-sm" aria-live="polite">
            {s.cards.step ?? "Downloading"}…
          </p>
        )}
        {s.cards.error && !s.cards.syncing && <ErrorNote error={s.cards.error} />}
        <Button variant="secondary" onClick={updateCards} disabled={s.cards.syncing}>
          {s.cards.syncing ? "Updating…" : "Update card data"}
        </Button>
      </Card>

      <Card className="space-y-3">
        <h2 className="text-lg font-semibold">Updates</h2>
        <UpdatesCard s={s} onAuto={setAutoUpdate} onCheck={checkForUpdate} refresh={refresh} />
      </Card>

      <Card className="space-y-2">
        <h2 className="text-lg font-semibold">Your data</h2>
        <p className="text-sm text-ink-2">
          Decks, runs and game logs are kept in this folder. A new version of the app uses the same folder, so they
          carry over. Delete it to start fresh.
        </p>
        <p className="break-all rounded-md bg-surface-2 px-3 py-2 font-mono text-sm">{s.data_folder}</p>
      </Card>

      <Card className="space-y-3">
        <h2 className="text-lg font-semibold">Close the app</h2>
        <p className="text-sm text-ink-2">
          Stops the engines and closes the app. Runs that are playing pick up where they left off next time you open it.
        </p>
        {closing ? (
          <p className="text-sm">Closing… You can close this window.</p>
        ) : (
          <Button variant="danger" onClick={quit}>
            Quit mtg-sim
          </Button>
        )}
      </Card>
    </div>
  );
}

function UpdatesCard({
  s,
  onAuto,
  onCheck,
  refresh,
}: {
  s: AppStatus;
  onAuto: (on: boolean) => void;
  onCheck: () => void;
  refresh: () => Promise<unknown>;
}) {
  const u = s.update;
  if (!u || !u.enabled) {
    return (
      <p className="text-sm text-ink-2">
        This copy of mtg-sim ({s.version}) doesn&apos;t look for updates. New versions are on{" "}
        <a
          href={`https://github.com/${s.repo}/releases`}
          target="_blank"
          rel="noreferrer"
          className="text-accent underline"
        >
          GitHub
        </a>
        .
      </p>
    );
  }
  const installable = u.kind !== null;
  return (
    <>
      <p className="text-sm text-ink-2">
        {installable
          ? "mtg-sim checks GitHub for a new version when it starts and every few hours. With automatic updates on, it downloads the new version in the background and installs it when you close the app. Your decks and runs carry over."
          : "mtg-sim checks GitHub for a new version when it starts and every few hours. This copy wasn't installed with the installer or the AppImage, so it can't install updates itself; it tells you when one is out."}
      </p>
      {installable && (
        <label className="flex min-h-[44px] items-center gap-3 text-sm">
          <input
            type="checkbox"
            className="h-5 w-5"
            checked={s.auto_update}
            onChange={(e) => onAuto(e.target.checked)}
          />
          Update automatically
        </label>
      )}
      <p className="text-sm" aria-live="polite">
        {u.available ? (
          <UpdateNote update={u} playing={s.playing_run !== null} refresh={refresh} />
        ) : u.state === "checking" ? (
          "Checking…"
        ) : u.checked_at ? (
          `You have the newest version (${s.version}).`
        ) : (
          `You have version ${s.version}. Not checked yet (the app needs an internet connection to check).`
        )}
      </p>
      <Button variant="secondary" onClick={onCheck} disabled={u.state === "checking" || u.state === "downloading"}>
        Check for updates
      </Button>
    </>
  );
}
