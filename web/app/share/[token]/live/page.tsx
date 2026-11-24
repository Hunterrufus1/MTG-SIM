"use client";

import { useParams } from "next/navigation";
import { LiveRun } from "@/components/live";

export default function Page() {
  const { token } = useParams<{ token: string }>();
  return <LiveRun base={`/share/${token}`} canShowHands={false} />;
}
