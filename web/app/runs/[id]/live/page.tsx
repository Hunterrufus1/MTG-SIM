"use client";

import { useParams } from "next/navigation";
import { LiveRun } from "@/components/live";
import { RequireUser } from "@/components/ui";

export default function Page() {
  const { id } = useParams<{ id: string }>();
  return (
    <RequireUser>
      <LiveRun base={`/runs/${id}`} canShowHands />
    </RequireUser>
  );
}
