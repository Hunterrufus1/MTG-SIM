// The crash screen's text (components/crash.tsx), kept here so it can be tested without a browser.

/** What the crash screen shows and copies: enough for a bug report without opening the browser console. */
export function crashReport(error: Error & { digest?: string }, version: string | null, where: string): string {
  const stack = (error.stack ?? "").split("\n").slice(0, 8).join("\n");
  return [
    `mtg-sim ${version ?? "(version unknown)"}`,
    `Page: ${where}`,
    `Browser: ${typeof navigator === "undefined" ? "unknown" : navigator.userAgent}`,
    `Error: ${error.name}: ${error.message}`,
    ...(error.digest ? [`Digest: ${error.digest}`] : []),
    ...(stack ? ["", stack] : []),
  ].join("\n");
}

/** A page's code was replaced by a newer version (the app updated) while this one was open. */
export function isStaleCode(error: Error): boolean {
  return (
    error.name === "ChunkLoadError" ||
    /Loading (CSS )?chunk [\w-]+ failed|Failed to fetch dynamically imported module/i.test(error.message)
  );
}
