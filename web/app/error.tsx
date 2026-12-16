"use client";

import { CrashScreen } from "@/components/crash";

// Any page that throws while drawing shows this inside the normal layout, instead of Next.js's blank
// "Application error: a client-side exception has occurred" screen (KI-41).
export default function PageError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return <CrashScreen error={error} reset={reset} />;
}
