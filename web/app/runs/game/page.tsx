"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { PlayLog } from "@/components/games";

function Inner() {
  const q = useSearchParams();
  const id = q.get("id") ?? "";
  const n = q.get("n") ?? "0";
  return <PlayLog key={`${id}/${n}`} runId={id} index={n} />;
}

export default function Page() {
  return (
    <Suspense>
      <Inner />
    </Suspense>
  );
}
