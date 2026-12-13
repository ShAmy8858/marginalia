"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { ArrowUpRight, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { corpus } from "@/config/site";
import { cn } from "@/lib/cn";

import { ApiProblem, getPassage } from "../api";
import { segments } from "../highlight";
import type { Note, Passage } from "../schema";

export type DrawerTarget = { note: Note; spans: [number, number][] };

type Props = {
  target: DrawerTarget | null;
  token?: string | null;
  wide: boolean;
  onClose: () => void;
};

type Loaded = { id: string; passage: Passage } | { id: string; error: string };

/** Passages already read in this tab, so reopening a note is instant. */
const cache = new Map<string, Passage>();

export function SourceDrawer({ target, token, wide, onClose }: Props) {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const body = useRef<HTMLDivElement>(null);
  const passageId = target?.note.passageId ?? null;

  useEffect(() => {
    if (!passageId) return;
    const cached = cache.get(passageId);
    if (cached) {
      setLoaded({ id: passageId, passage: cached });
      return;
    }
    const controller = new AbortController();
    getPassage(passageId, token, controller.signal)
      .then((passage) => {
        cache.set(passageId, passage);
        setLoaded({ id: passageId, passage });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        const message =
          error instanceof ApiProblem ? error.message : "The passage could not be loaded. Try again.";
        setLoaded({ id: passageId, error: message });
      });
    return () => controller.abort();
  }, [passageId, token]);

  const current = loaded && loaded.id === passageId ? loaded : null;
  const passage = current && "passage" in current ? current.passage : null;

  // Bring the highlighted words into view once the passage is drawn.
  useEffect(() => {
    if (!passage) return;
    const frame = requestAnimationFrame(() => {
      body.current?.querySelector("[data-first-highlight]")?.scrollIntoView({ block: "center" });
    });
    return () => cancelAnimationFrame(frame);
  }, [passage]);

  const note = target?.note;
  const isUpload = passage?.source === "upload" || note?.url === null;

  return (
    <Dialog.Root open={target !== null} onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay fixed inset-0 z-40 bg-ink/20" />
        <Dialog.Content
          aria-describedby={undefined}
          className={cn(
            "fixed z-50 flex flex-col bg-paper text-ink outline-none",
            wide
              ? "drawer inset-y-0 right-0 w-[min(38rem,100vw)] shadow-drawer"
              : "sheet inset-x-0 bottom-0 max-h-[86dvh] rounded-t-lg shadow-sheet",
          )}
        >
          {!wide ? <div aria-hidden="true" className="mx-auto mt-2.5 h-1 w-10 rounded-full bg-rule" /> : null}
          <header className="flex items-start gap-4 border-b border-rule px-6 pt-5 pb-4">
            <div className="min-w-0 flex-1">
              <p className="font-mono text-sm text-oxblood">Note {note?.n}</p>
              <Dialog.Title className="mt-1 font-serif text-[1.375rem] leading-tight font-medium text-ink">
                {note?.title ?? "Source"}
              </Dialog.Title>
              {note ? (
                <p className="mt-1.5 font-sans text-[0.8125rem] leading-snug text-graphite">
                  {note.page !== null ? `Page ${note.page}` : note.headingPath.join(" › ")}
                </p>
              ) : null}
            </div>
            <Dialog.Close
              className="-mr-2 inline-flex size-11 shrink-0 items-center justify-center rounded-sm text-graphite hover:text-ink"
              aria-label="Close the source"
            >
              <X className="size-4" strokeWidth={1.5} aria-hidden="true" />
            </Dialog.Close>
          </header>

          <div
            ref={body}
            // Focusable so the passage can be scrolled from the keyboard.
            tabIndex={0}
            className="min-h-0 flex-1 overflow-y-auto px-6 py-6 focus-visible:outline-offset-[-2px]"
          >
            {passage && target ? (
              <PassageText passage={passage} spans={target.spans} />
            ) : current && "error" in current ? (
              <p className="font-sans text-sm text-oxblood" role="alert">
                {current.error}
              </p>
            ) : (
              <p className="font-sans text-sm text-graphite" role="status">
                Opening the passage…
              </p>
            )}
          </div>

          <footer className="border-t border-rule px-6 py-4 font-sans text-[0.8125rem] text-graphite">
            {isUpload ? (
              <p>From your file. It is deleted when your hour is up.</p>
            ) : (
              <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
                {note?.url ? (
                  <a
                    href={note.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 text-sm font-medium text-oxblood underline"
                  >
                    Open the original page
                    <ArrowUpRight className="size-4" strokeWidth={1.5} aria-hidden="true" />
                    <span className="sr-only">(opens in a new tab)</span>
                  </a>
                ) : null}
                <p>
                  {corpus.name}, {passage?.licence ?? corpus.licence}
                </p>
              </div>
            )}
          </footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function PassageText({ passage, spans }: { passage: Passage; spans: [number, number][] }) {
  const parts = segments(passage.text, spans);
  const firstHighlight = parts.findIndex((part) => part.highlighted);
  return (
    <div className="font-serif text-reading leading-relaxed">
      {passage.before ? (
        <p className="mb-4 whitespace-pre-line text-graphite">
          <span aria-hidden="true">… </span>
          {passage.before.trim()}
        </p>
      ) : null}
      <p className="whitespace-pre-line text-ink">
        {parts.map((part, index) =>
          part.highlighted ? (
            <mark
              key={index}
              className="highlight-stroke"
              data-draw="true"
              data-first-highlight={index === firstHighlight ? "" : undefined}
              style={{ ["--delay" as string]: `${part.order * 80}ms` }}
            >
              {part.text}
            </mark>
          ) : (
            <span key={index}>{part.text}</span>
          ),
        )}
      </p>
      {passage.after ? (
        <p className="mt-4 whitespace-pre-line text-graphite">
          {passage.after.trim()}
          <span aria-hidden="true"> …</span>
        </p>
      ) : null}
      {firstHighlight === -1 ? (
        <p className="mt-6 font-sans text-[0.8125rem] text-graphite">
          The answer paraphrases this passage, so no exact words are marked.
        </p>
      ) : null}
    </div>
  );
}
