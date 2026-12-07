"use client";

import { ArrowDownRight, ArrowUpRight, Bell, CircleAlert, FileText, Radar, ShieldAlert, Sparkles, Waypoints } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api-client";

type Note = { time: string; kind: string; text: string; telegram: "sent" | "error" | null };

const KIND: Record<string, { Icon: typeof Bell; tone: string }> = {
  entry: { Icon: ArrowUpRight, tone: "bg-primary/12 text-primary" },
  exit: { Icon: ArrowDownRight, tone: "bg-teal/12 text-teal" },
  alert: { Icon: Bell, tone: "bg-primary/12 text-primary" },
  risk: { Icon: ShieldAlert, tone: "bg-warn/12 text-warn" },
  error: { Icon: CircleAlert, tone: "bg-danger/12 text-danger" },
  report: { Icon: FileText, tone: "bg-white/[0.06] text-text-2" },
  research: { Icon: Sparkles, tone: "bg-violet/12 text-violet" },
  regime: { Icon: Waypoints, tone: "bg-blue/12 text-blue" },
  status: { Icon: Radar, tone: "bg-white/[0.06] text-text-2" },
};

const SEEN_KEY = "vektor.notes.seen";
const EVERY_MS = 60_000;

function readSeen() {
  try {
    return localStorage.getItem(SEEN_KEY) ?? "";
  } catch {
    return "";
  }
}

function writeSeen(iso: string) {
  try {
    localStorage.setItem(SEEN_KEY, iso);
  } catch {
    // private window: the dot simply shows again next time
  }
}

/** The bot's messages (trades, alerts, reports) inside the app, not only in Telegram. */
export function NotificationBell() {
  const t = useTranslations("nav");
  const f = useFormatter();
  const [notes, setNotes] = useState<Note[] | null>(null);
  const [seen, setSeen] = useState(readSeen); // the badge only renders after the first load, so no hydration gap
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let alive = true;
    const load = () =>
      api<Note[]>("/notifications")
        .then((r) => alive && setNotes(r))
        .catch(() => alive && setNotes((n) => n ?? []));
    load();
    const id = setInterval(load, EVERY_MS);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, []);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const unread = (notes ?? []).filter((n) => n.time > seen).length;
  const toggle = () => {
    const next = !open;
    setOpen(next);
    if (next && notes?.length) {
      writeSeen(notes[0].time);
      setSeen(notes[0].time);
    }
  };

  return (
    <div ref={box} className="relative">
      <button
        type="button"
        onClick={toggle}
        aria-expanded={open}
        aria-label={unread ? t("notesUnread", { n: unread }) : t("notes")}
        className="relative inline-flex size-8 items-center justify-center rounded-full border border-line text-text-2 hover:border-line-strong hover:text-text"
      >
        <Bell className="size-4" aria-hidden />
        {unread > 0 && (
          <span className="absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-primary px-1 font-mono text-[10px] font-semibold text-bg">
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>
      {open && (
        <div className="fixed inset-x-3 top-16 z-50 overflow-hidden rounded-2xl border border-line-strong bg-bg-2 shadow-2xl sm:absolute sm:inset-x-auto sm:right-0 sm:top-10 sm:w-[380px]">
          <h2 className="border-b border-line px-4 py-3 text-[14px] font-semibold">{t("notes")}</h2>
          {notes === null ? (
            <p className="px-4 py-8 text-center text-[13px] text-text-2">…</p>
          ) : notes.length === 0 ? (
            <p className="px-4 py-8 text-center text-[13px] text-text-2">{t("notesNone")}</p>
          ) : (
            <ol className="max-h-[min(70vh,520px)] overflow-y-auto">
              {notes.slice(0, 30).map((n, i) => {
                const k = KIND[n.kind] ?? KIND.status;
                return (
                  <li key={`${n.time}-${i}`} className="flex gap-3 border-b border-line/60 px-4 py-3 last:border-0">
                    <span className={`flex size-8 shrink-0 items-center justify-center rounded-[10px] ${k.tone}`}>
                      <k.Icon className="size-4" aria-hidden />
                    </span>
                    <div className="flex min-w-0 flex-1 flex-col gap-1">
                      <p className="line-clamp-4 whitespace-pre-line text-[13px] leading-snug">{n.text}</p>
                      <span className="font-mono text-[11px] text-text-2 tabular">
                        {f.relativeTime(new Date(n.time))}
                        {n.telegram === "error" && <span className="ml-2 text-warn">· {t("notesTgFailed")}</span>}
                      </span>
                    </div>
                  </li>
                );
              })}
            </ol>
          )}
        </div>
      )}
    </div>
  );
}
