"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type AppStatus, type Run } from "@/lib/api";
import { links } from "@/lib/links";
import { Button } from "@/components/ui";

const ACTIVE = new Set(["queued", "running", "cancelling"]);

/** Compares "1.2.3" style versions; a leading "v" is ignored. */
export function newer(latest: string, current: string): boolean {
  const parts = (v: string) =>
    v
      .replace(/^[vV]/, "")
      .split("-")[0]
      .split(".")
      .map((x) => Number(x) || 0);
  const a = parts(latest);
  const b = parts(current);
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    if ((a[i] ?? 0) !== (b[i] ?? 0)) return (a[i] ?? 0) > (b[i] ?? 0);
  }
  return false;
}

/** The app's status, polled: quickly while card data downloads, slowly otherwise. */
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
      if (!stopped) timer = setTimeout(tick, s?.cards.syncing ? 2000 : 30000);
    };
    tick();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [refresh]);
  return { status, refresh };
}

/** The newest release on GitHub, if it's newer than this app. Checked once per launch. */
function useUpdate(status: AppStatus | null) {
  const [latest, setLatest] = useState<{ tag: string; url: string } | null>(null);
  const checked = useRef(false);
  useEffect(() => {
    if (!status || checked.current || status.version.endsWith("-dev")) return;
    checked.current = true;
    fetch(`https://api.github.com/repos/${status.repo}/releases/latest`)
      .then((r) => (r.ok ? r.json() : null))
      .then((r: { tag_name?: string; html_url?: string } | null) => {
        if (r?.tag_name && r.html_url && newer(r.tag_name, status.version)) {
          setLatest({ tag: r.tag_name, url: r.html_url });
        }
      })
      .catch(() => {});
  }, [status]);
  return latest;
}

/** Card data downloading, engine missing, or a newer version: one line under the menu. */
export function AppBanner() {
  const { status, refresh } = useAppStatus();
  const update = useUpdate(status);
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
  if (update) {
    notes.push(
      <span key="update">
        Version {update.tag.replace(/^v/, "")} is out (you have {status.version}).{" "}
        <a href={update.url} target="_blank" rel="noreferrer" className="text-accent underline">
          Download it from GitHub
        </a>
        . Your decks and runs carry over.
      </span>,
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
