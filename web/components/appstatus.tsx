"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type AppStatus, type AppUpdate, type Run } from "@/lib/api";
import { links } from "@/lib/links";
import { Button } from "@/components/ui";

const ACTIVE = new Set(["queued", "running", "cancelling"]);

/** The app's status, polled: quickly while card data or an update downloads, slowly otherwise. */
export function useAppStatus() {
  const [status, setStatus] = useState<AppStatus | null>(null);
  const refresh = useCallback(async () => {
    try {
      const s = await api<AppStatus>("/app/status");
      setStatus(s);
      return s;
    } catch {
      return null;
    }
  }, []);
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    const tick = async () => {
      const s = await refresh();
      const busy = s?.cards.syncing || s?.update?.state === "downloading" || s?.update?.state === "checking";
      if (!stopped) timer = setTimeout(tick, busy ? 2000 : 30000);
    };
    tick();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [refresh]);
  return { status, refresh };
}

/** Closes the app, installs the downloaded version and starts it. */
export async function restartToUpdate() {
  await api("/app/update/restart", { method: "POST" });
}

/** A new version: downloading, ready to install, or (for copies that can't install themselves) a link. */
export function UpdateNote({
  update,
  playing,
  refresh,
}: {
  update: AppUpdate;
  playing: boolean;
  refresh: () => Promise<unknown>;
}) {
  const [restarting, setRestarting] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  if (!update.available || !update.version) return null;
  const v = update.version;
  const link = update.url ? (
    <a href={update.url} target="_blank" rel="noreferrer" className="text-accent underline">
      download it from GitHub
    </a>
  ) : (
    "download it from GitHub"
  );
  if (!update.can_install) {
    return (
      <span>
        Version {v} is out. To update this copy, {link}. Your decks and runs carry over.
      </span>
    );
  }
  if (restarting)
    return <span aria-live="polite">Installing version {v}. The app opens again when it&apos;s done.</span>;
  if (update.state === "downloading") {
    const pct = update.progress !== null ? ` ${Math.round(update.progress * 100)}%` : "";
    return (
      <span aria-live="polite">
        Downloading version {v}…{pct}
      </span>
    );
  }
  const act = async (path: string, then?: () => void) => {
    setFailed(null);
    try {
      await api(path, { method: "POST" });
      then?.();
      await refresh();
    } catch (e) {
      setFailed(e instanceof Error ? e.message : String(e));
    }
  };
  if (update.state === "ready") {
    return (
      <span className="flex flex-wrap items-center gap-3">
        <span>
          Version {v} is ready.{" "}
          {update.auto ? "It installs when you close the app, or restart now." : "Restart the app to install it."}
          {playing ? " The run that's playing picks up where it left off." : ""}
        </span>
        <Button variant="secondary" onClick={() => act("/app/update/restart", () => setRestarting(true))}>
          Restart and update
        </Button>
        {failed && <span className="text-critical">{failed}</span>}
      </span>
    );
  }
  return (
    <span className="flex flex-wrap items-center gap-3">
      <span>
        {update.state === "error"
          ? `Version ${v} didn't download (${update.error ?? "unknown error"}).`
          : `Version ${v} is out.`}{" "}
        Your decks and runs carry over.
      </span>
      <Button variant="secondary" onClick={() => act("/app/update/download")}>
        {update.state === "error" ? "Try again" : "Download update"}
      </Button>
      {failed && <span className="text-critical">{failed}</span>}
    </span>
  );
}

/** Card data downloading, engine missing, or a newer version: one line under the menu. */
export function AppBanner() {
  const { status, refresh } = useAppStatus();
  if (!status) return null;
  const notes: React.ReactNode[] = [];
  const c = status.cards;
  if (c.syncing) {
    notes.push(
      <span key="sync" aria-live="polite">
        {c.step ?? "Downloading card data"}… This happens once, on first launch, and takes a minute or two. Decks
        can&apos;t be checked until it&apos;s done.
      </span>,
    );
  } else if (c.cards === 0) {
    notes.push(
      <span key="nocards" className="flex flex-wrap items-center gap-3">
        <span>
          {c.error ?? "The card data isn't downloaded yet."} It&apos;s needed to check decks against the rules.
        </span>
        <Button
          variant="secondary"
          onClick={async () => {
            await api("/app/cards/update", { method: "POST" }).catch(() => {});
            await refresh();
          }}
        >
          Download card data
        </Button>
      </span>,
    );
  }
  if (status.engine_problem) notes.push(<span key="engine">{status.engine_problem}</span>);
  if (status.update?.available) {
    notes.push(
      <UpdateNote key="update" update={status.update} playing={status.playing_run !== null} refresh={refresh} />,
    );
  }
  if (!notes.length) return null;
  return (
    <div className="border-b border-line bg-surface-2">
      <div className="mx-auto max-w-5xl space-y-1 px-4 py-2 text-sm text-ink-2">{notes}</div>
    </div>
  );
}

type Finished = { id: number; text: string };

/** Tells the user when a run finishes, wherever they are in the app: a desktop notification if they
 * allowed them, and a note in the corner either way. */
export function RunNotifier() {
  const seen = useRef<Map<number, string> | null>(null);
  const [done, setDone] = useState<Finished[]>([]);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    const tick = async () => {
      try {
        const runs = await api<Run[]>("/runs?limit=20");
        const before = seen.current;
        const now = new Map(runs.map((r) => [r.id, r.status]));
        if (before) {
          for (const r of runs) {
            const was = before.get(r.id);
            if (!r.notify || !was || !ACTIVE.has(was) || ACTIVE.has(r.status)) continue;
            if (r.status !== "finished" && r.status !== "failed") continue;
            const names = r.decks.map((d) => d.name).join(" vs ");
            const text =
              r.status === "finished"
                ? `Your ${r.game_count.toLocaleString()}-game run is ready: ${names}`
                : `Your ${r.game_count.toLocaleString()}-game run failed: ${names}`;
            setDone((d) => [...d.filter((x) => x.id !== r.id), { id: r.id, text }]);
            if (typeof Notification !== "undefined" && Notification.permission === "granted") {
              try {
                new Notification("mtg-sim", { body: text });
              } catch {
                // some embedded browsers have the API but refuse it; the note in the corner still shows
              }
            }
          }
        }
        seen.current = now;
      } catch {
        // the app is closing or restarting; try again shortly
      }
      if (!stopped) timer = setTimeout(tick, 10000);
    };
    tick();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, []);

  if (!done.length) return null;
  return (
    <div className="fixed bottom-3 right-3 z-20 w-[min(22rem,calc(100vw-1.5rem))] space-y-2" role="status">
      {done.map((d) => (
        <div key={d.id} className="rounded-lg border border-line bg-surface p-3 text-sm shadow">
          <p>{d.text}</p>
          <div className="mt-2 flex gap-3">
            <Link
              href={links.run(d.id)}
              className="inline-flex min-h-[44px] items-center text-accent"
              onClick={() => setDone((x) => x.filter((y) => y.id !== d.id))}
            >
              Open the report
            </Link>
            <button className="min-h-[44px] text-ink-2" onClick={() => setDone((x) => x.filter((y) => y.id !== d.id))}>
              Dismiss
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}

/** Asks once for desktop notifications, when the user starts a run that should notify them. */
export async function askForNotifications() {
  if (typeof Notification === "undefined" || Notification.permission !== "default") return;
  try {
    await Notification.requestPermission();
  } catch {
    // not available here; the in-app note still shows
  }
}
