"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { crashReport, isStaleCode } from "@/lib/crash";

const RELOADED = "mtgsim-reloaded-after-update";

/**
 * Shown instead of a page when its code throws while drawing it. The page's own state is lost, but the
 * rest of the app still works: "Try again" redraws the page, "Reload" loads it fresh.
 */
export function CrashScreen({ error, reset }: { error: Error & { digest?: string }; reset?: () => void }) {
  const [version, setVersion] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const where = typeof window === "undefined" ? "" : window.location.pathname + window.location.search;

  useEffect(() => {
    console.error(error);
    // Old page code asking for files a newer version removed: reload once to get the new code.
    if (isStaleCode(error)) {
      try {
        if (sessionStorage.getItem(RELOADED) !== where) {
          sessionStorage.setItem(RELOADED, where);
          window.location.reload();
          return;
        }
      } catch {
        // storage blocked: show the screen instead
      }
    }
    fetch("/api/app/status")
      .then((r) => (r.ok ? r.json() : null))
      .then((s: { version?: string } | null) => setVersion(s?.version ?? null))
      .catch(() => {});
  }, [error, where]);

  const report = crashReport(error, version, where);

  async function copy() {
    try {
      await navigator.clipboard.writeText(report);
      setCopied(true);
    } catch {
      // clipboard refused: the text is on screen to select by hand
      setCopied(false);
    }
  }

  return (
    <div role="alert" className="space-y-4 rounded-lg border border-critical bg-surface p-4">
      <div className="space-y-1">
        <h1 className="text-xl font-semibold">Something went wrong on this page</h1>
        <p className="text-sm text-ink-2">
          Your decks and runs are safe. Try again, or reload the page. If it keeps happening, copy the details below and
          send them with what you clicked just before.
        </p>
      </div>
      <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-md bg-surface-2 p-3 text-xs">
        {report}
      </pre>
      <div className="flex flex-wrap gap-3">
        {reset && (
          <button
            type="button"
            onClick={reset}
            className="min-h-11 rounded-md bg-accent px-4 text-sm font-semibold text-accent-ink"
          >
            Try again
          </button>
        )}
        <button
          type="button"
          onClick={() => window.location.reload()}
          className="min-h-11 rounded-md border border-line px-4 text-sm font-semibold"
        >
          Reload page
        </button>
        <button type="button" onClick={copy} className="min-h-11 rounded-md border border-line px-4 text-sm">
          {copied ? "✓ Copied" : "Copy details"}
        </button>
        <Link href="/" className="flex min-h-11 items-center rounded-md px-4 text-sm text-ink-2 underline">
          Home
        </Link>
      </div>
    </div>
  );
}
