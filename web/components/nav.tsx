"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import { useSession } from "./ui";

const links = [
  { href: "/decks", label: "Decks" },
  { href: "/runs/new", label: "New run" },
  { href: "/runs", label: "My runs" },
];

export function Nav() {
  const { user, refresh } = useSession();
  const path = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);

  async function signOut() {
    await api("/auth/logout", { method: "POST" });
    await refresh();
    router.push("/");
  }

  return (
    <nav className="border-b border-line bg-surface">
      <div className="mx-auto flex max-w-5xl items-center justify-between gap-3 px-4 py-2">
        <Link href="/" className="py-2 text-lg font-semibold tracking-tight">
          mtg-sim
        </Link>
        <button
          className="min-h-[44px] px-2 sm:hidden"
          aria-expanded={open}
          aria-label="Menu"
          onClick={() => setOpen(!open)}
        >
          ☰
        </button>
        <div
          className={`${open ? "flex" : "hidden"} absolute left-0 right-0 top-14 z-10 flex-col gap-1 border-b border-line bg-surface px-4 pb-3 sm:static sm:flex sm:flex-row sm:items-center sm:gap-4 sm:border-0 sm:p-0`}
        >
          {links.map((l) => (
            <Link
              key={l.href}
              href={l.href}
              onClick={() => setOpen(false)}
              className={`py-2 text-sm ${path === l.href ? "font-semibold text-ink" : "text-ink-2 hover:text-ink"}`}
            >
              {l.label}
            </Link>
          ))}
          {user ? (
            <button onClick={signOut} className="py-2 text-left text-sm text-ink-2 hover:text-ink">
              Sign out
            </button>
          ) : (
            <Link href="/signin" className="py-2 text-sm text-ink-2 hover:text-ink">
              Sign in
            </Link>
          )}
        </div>
      </div>
    </nav>
  );
}
