"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Button } from "./ui";

function keyBytes(b64: string): Uint8Array<ArrayBuffer> {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  const out = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}

/** "Notify this browser" button. Hidden when the server has no push keys or the browser can't do push. */
export function PushToggle() {
  const [key, setKey] = useState<string | null>(null);
  const [state, setState] = useState<"off" | "on" | "denied" | "busy">("off");

  useEffect(() => {
    if (typeof window === "undefined" || !("serviceWorker" in navigator) || !("PushManager" in window)) return;
    api<{ public_key: string | null }>("/push/key")
      .then(async (k) => {
        setKey(k.public_key);
        if (!k.public_key) return;
        if (Notification.permission === "denied") setState("denied");
        const reg = await navigator.serviceWorker.getRegistration();
        if (reg && (await reg.pushManager.getSubscription())) setState("on");
      })
      .catch(() => {});
  }, []);

  if (!key) return null;
  if (state === "on") return <span className="self-center text-sm text-good">✓ This browser will be notified</span>;
  if (state === "denied")
    return (
      <span className="self-center text-sm text-ink-2">Notifications are blocked for this site in your browser.</span>
    );

  async function enable() {
    setState("busy");
    try {
      const reg = await navigator.serviceWorker.register("/sw.js");
      await navigator.serviceWorker.ready;
      const perm = await Notification.requestPermission();
      if (perm !== "granted") {
        setState(perm === "denied" ? "denied" : "off");
        return;
      }
      const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key!) });
      await api("/push/subscribe", { method: "POST", json: sub.toJSON() });
      setState("on");
    } catch {
      setState("off");
    }
  }

  return (
    <Button variant="secondary" onClick={enable} disabled={state === "busy"}>
      🔔 Notify this browser too
    </Button>
  );
}
