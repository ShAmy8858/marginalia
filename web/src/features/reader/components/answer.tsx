"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { cn } from "@/lib/cn";
import { plural, sectionOf } from "@/lib/format";

import { marginHeight, placeNotes } from "../layout";
import { firstCitations, paragraphs, type Turn } from "../reducer";
import { perSentence, visibleWords, wordCount } from "../reveal";
import type { Note } from "../schema";
import { useReveal } from "../use-reveal";

type Active = { kind: "sentence"; position: number } | { kind: "note"; n: number } | null;
type Line = { key: string; x1: number; y1: number; x2: number; y2: number };

type Props = {
  turn: Turn;
  /** The newest answer, still being revealed. */
  live: boolean;
  /** Wide screens have the margin column; narrow ones use superscripts and a sheet. */
  wide: boolean;
  onOpen: (n: number, trigger: HTMLElement) => void;
  /** The refusal block, when the handbook has no answer. */
  children?: ReactNode;
};

const NOTE_GAP = 14;

export function AnswerView({ turn, live, wide, onOpen, children }: Props) {
  const texts = useMemo(() => turn.sentences.map((s) => s.text), [turn.sentences]);
  const total = useMemo(() => texts.reduce((sum, text) => sum + wordCount(text), 0), [texts]);
  const revealed = useReveal(total, live);
  const shown = perSentence(texts, revealed);
  const complete = turn.sentences.map((s, i) => shown[i] === wordCount(s.text));
  const completeCount = complete.filter(Boolean).length;

  // The API numbers sentences in order; map each to its position here.
  const position = useMemo(() => new Map(turn.sentences.map((s, i) => [s.index, i])), [turn.sentences]);
  const first = useMemo(() => firstCitations(turn.sentences), [turn.sentences]);
  const notes = turn.notes.filter((note) => {
    const at = position.get(first.get(note.n) ?? -1);
    return at !== undefined && complete[at];
  });

  const article = useRef<HTMLElement>(null);
  const column = useRef<HTMLDivElement>(null);
  const margin = useRef<HTMLOListElement>(null);
  const sentenceEls = useRef(new Map<number, HTMLSpanElement>());
  const noteEls = useRef(new Map<number, HTMLLIElement>());
  const [tops, setTops] = useState<Map<number, number>>(new Map());
  const [height, setHeight] = useState(0);
  const [active, setActive] = useState<Active>(null);
  const [lines, setLines] = useState<Line[]>([]);

  const noteKey = notes.map((note) => note.n).join(",");

  const measure = useCallback(() => {
    const list = margin.current;
    if (!wide || !list) return;
    const base = list.getBoundingClientRect().top;
    const boxes = noteKey
      .split(",")
      .filter(Boolean)
      .map(Number)
      .map((n) => {
        const at = position.get(first.get(n) ?? -1);
        const rect = at === undefined ? undefined : sentenceEls.current.get(at)?.getClientRects()[0];
        return {
          key: n,
          desired: rect ? Math.max(0, rect.top - base) : 0,
          height: noteEls.current.get(n)?.offsetHeight ?? 48,
        };
      });
    const placed = placeNotes(boxes, NOTE_GAP);
    setTops(placed);
    setHeight(marginHeight(boxes, placed));
  }, [wide, noteKey, position, first]);

  useLayoutEffect(measure, [measure, completeCount]);

  useEffect(() => {
    if (!wide || !article.current) return;
    const observer = new ResizeObserver(() => measure());
    observer.observe(article.current);
    void document.fonts?.ready.then(() => measure());
    return () => observer.disconnect();
  }, [wide, measure]);

  // Which sentences and notes the reader is pointing at, and the leader lines between them.
  const pairs = useMemo<[number, number][]>(() => {
    if (!active) return [];
    if (active.kind === "sentence") {
      const sentence = turn.sentences[active.position];
      return sentence ? sentence.citations.map((c) => [active.position, c.n]) : [];
    }
    return turn.sentences.flatMap((s, i) => (s.citations.some((c) => c.n === active.n) ? [[i, active.n]] : [])) as [
      number,
      number,
    ][];
  }, [active, turn.sentences]);

  useLayoutEffect(() => {
    const box = article.current?.getBoundingClientRect();
    const edge = column.current?.getBoundingClientRect().right;
    if (!wide || !box || edge === undefined || pairs.length === 0) {
      setLines([]);
      return;
    }
    const next: Line[] = [];
    for (const [at, n] of pairs) {
      const rects = sentenceEls.current.get(at)?.getClientRects();
      const last = rects?.[rects.length - 1];
      const note = noteEls.current.get(n)?.getBoundingClientRect();
      if (!last || !note) continue;
      next.push({
        key: `${at}-${n}`,
        x1: edge - box.left + 10,
        y1: last.top - box.top + last.height * 0.6,
        x2: note.left - box.left - 6,
        y2: note.top - box.top + 11,
      });
    }
    setLines(next);
  }, [pairs, wide, tops]);

  const activeSentences = new Set(pairs.map(([at]) => at));
  const activeNotes = new Set(pairs.map(([, n]) => n));
  const noteByN = new Map(turn.notes.map((note) => [note.n, note]));

  return (
    <article
      ref={article}
      className="relative lg:grid lg:grid-cols-[minmax(0,66ch)_var(--margin-w)] lg:gap-x-14"
      aria-labelledby={`${turn.id}-q`}
    >
      <div ref={column} className="min-w-0">
        <h2 id={`${turn.id}-q`} className="font-serif text-title text-ink">
          {turn.question}
        </h2>
        <hr className="mt-4 mb-6 w-24 border-0 border-t border-oxblood" />

        {turn.sentences.length > 0 ? (
          <div className="space-y-5 font-serif text-reading text-ink lg:text-reading-lg">
            {paragraphs(turn.sentences).map((group) => (
              <p key={group[0]!.index}>
                {group.map((sentence) => {
                  const at = position.get(sentence.index)!;
                  const words = shown[at] ?? 0;
                  if (words === 0) return null;
                  return (
                    <span key={sentence.index}>
                      <span
                        ref={(el) => {
                          if (el) sentenceEls.current.set(at, el);
                          else sentenceEls.current.delete(at);
                        }}
                        className="sentence"
                        data-active={activeSentences.has(at) ? "true" : undefined}
                        onMouseEnter={() => complete[at] && setActive({ kind: "sentence", position: at })}
                        onMouseLeave={() => setActive(null)}
                      >
                        {visibleWords(sentence.text, words)}
                      </span>
                      {complete[at] ? (
                        <sup className="ml-0.5 inline-flex gap-1 align-super leading-none">
                          {sentence.citations.map((citation) => {
                            const note = noteByN.get(citation.n);
                            return (
                              <button
                                key={citation.n}
                                type="button"
                                onClick={(event) => onOpen(citation.n, event.currentTarget)}
                                onMouseEnter={() => setActive({ kind: "sentence", position: at })}
                                onMouseLeave={() => setActive(null)}
                                onFocus={() => setActive({ kind: "sentence", position: at })}
                                onBlur={() => setActive(null)}
                                aria-label={`Source ${citation.n}${note ? `: ${note.title}, ${sectionOf(note.headingPath)}` : ""}`}
                                className={cn(
                                  "-my-2 inline-flex min-h-6 min-w-6 items-center justify-center rounded-sm px-1 py-2 lg:min-h-0 lg:min-w-0 lg:px-0.5 lg:py-0",
                                  "font-mono text-[0.7em] font-medium text-oxblood hover:underline",
                                )}
                              >
                                {citation.n}
                              </button>
                            );
                          })}
                        </sup>
                      ) : null}{" "}
                    </span>
                  );
                })}
              </p>
            ))}
          </div>
        ) : null}

        <Status turn={turn} revealing={live && completeCount < turn.sentences.length} />
        {children}
      </div>

      {wide ? (
        <aside aria-label="Sources for this answer" className="margin-rule relative pl-6">
          <ol ref={margin} className="relative" style={{ minHeight: height }}>
            {notes.map((note) => (
              <li
                key={note.n}
                ref={(el) => {
                  if (el) noteEls.current.set(note.n, el);
                  else noteEls.current.delete(note.n);
                }}
                className="note-in absolute inset-x-0"
                style={{ top: tops.get(note.n) ?? 0, visibility: tops.has(note.n) ? "visible" : "hidden" }}
              >
                <MarginNote
                  note={note}
                  active={activeNotes.has(note.n)}
                  onOpen={onOpen}
                  onPoint={(on) => setActive(on ? { kind: "note", n: note.n } : null)}
                />
              </li>
            ))}
          </ol>
        </aside>
      ) : null}

      {wide && lines.length ? (
        <svg aria-hidden="true" className="pointer-events-none absolute inset-0 size-full overflow-visible">
          {lines.map((line) => (
            <g key={line.key} className="text-oxblood">
              <circle cx={line.x1} cy={line.y1} r={2.25} fill="currentColor" />
              <path
                d={`M ${line.x1} ${line.y1} L ${line.x2} ${line.y2}`}
                pathLength={1}
                style={{ ["--length" as string]: 1 }}
                className="leader"
                fill="none"
                stroke="currentColor"
                strokeWidth={1}
              />
            </g>
          ))}
        </svg>
      ) : null}
    </article>
  );
}

function MarginNote({
  note,
  active,
  onOpen,
  onPoint,
}: {
  note: Note;
  active: boolean;
  onOpen: (n: number, trigger: HTMLElement) => void;
  onPoint: (on: boolean) => void;
}) {
  const where = note.page !== null ? `Page ${note.page}` : sectionOf(note.headingPath);
  return (
    <button
      type="button"
      onClick={(event) => onOpen(note.n, event.currentTarget)}
      onMouseEnter={() => onPoint(true)}
      onMouseLeave={() => onPoint(false)}
      onFocus={() => onPoint(true)}
      onBlur={() => onPoint(false)}
      className={cn(
        "group grid w-full grid-cols-[1.5rem_1fr] gap-x-1 rounded-sm py-1 pr-1 text-left",
        "transition-colors duration-(--dur-hover)",
        active && "bg-raised",
      )}
    >
      <span className="pt-px font-mono text-sm font-medium text-oxblood tabular">{note.n}</span>
      <span className="min-w-0">
        <span className="block font-sans text-sm leading-snug font-medium text-ink group-hover:underline">
          {note.title}
        </span>
        {where && where !== note.title ? (
          <span className="mt-0.5 block font-sans text-[0.8125rem] leading-snug text-graphite">{where}</span>
        ) : null}
      </span>
    </button>
  );
}

function Status({ turn, revealing }: { turn: Turn; revealing: boolean }) {
  if (turn.status === "waiting") {
    return (
      <p className="font-sans text-sm text-graphite" role="status">
        Searching the {turn.scope === "upload" ? "file" : "handbook"}…
      </p>
    );
  }
  if (turn.status === "streaming" && turn.sentences.length === 0 && !turn.refusal) {
    return (
      <p className="font-sans text-sm text-graphite" role="status">
        Reading the passages it found…
      </p>
    );
  }
  return (
    <>
      {turn.error ? (
        <p className="mt-6 font-sans text-sm text-oxblood" role="alert">
          {turn.error.message}
        </p>
      ) : null}
      {turn.status === "done" && !revealing && turn.dropped > 0 && turn.sentences.length > 0 ? (
        <p className="mt-6 font-sans text-[0.8125rem] text-graphite">
          {plural(turn.dropped, "sentence")} the model wrote without a source{" "}
          {turn.dropped === 1 ? "was" : "were"} left out.
        </p>
      ) : null}
    </>
  );
}
