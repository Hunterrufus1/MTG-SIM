"use client";

import "./globals.css";
import { CrashScreen } from "@/components/crash";

// For errors in the layout itself (nav, app banner), which app/error.tsx can't catch.
export default function GlobalError({ error }: { error: Error & { digest?: string } }) {
  return (
    <html lang="en" translate="no">
      <body className="min-h-screen antialiased">
        <main className="mx-auto max-w-5xl px-4 py-6">
          <CrashScreen error={error} />
        </main>
      </body>
    </html>
  );
}
