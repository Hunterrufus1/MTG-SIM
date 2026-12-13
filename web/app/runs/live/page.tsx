"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { LiveRun } from "@/components/live";

function Inner() {
  const id = useSearchParams().get("id") ?? "";
  return <LiveRun key={id} runId={id} />;
}

export default function Page() {
  return (
    <Suspense>
      <Inner />
    </Suspense>
  );
}
