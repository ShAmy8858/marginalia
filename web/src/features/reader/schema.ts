import "@/lib/zod";
import { z } from "zod";

/** What the API sends. Every event is parsed before the reader's state sees it. */

const Hit = z.object({
  passageId: z.string(),
  title: z.string(),
  headingPath: z.array(z.string()),
  url: z.string().nullable(),
  page: z.number().int().nullable(),
});
export type Hit = z.infer<typeof Hit>;

export const MetaEvent = z.object({
  questionId: z.string(),
  lookedFor: z.string(),
  scope: z.enum(["corpus", "upload"]),
  bestSimilarity: z.number().nullable(),
});

export const NoteEvent = Hit.extend({ n: z.number().int().positive() });
export type Note = z.infer<typeof NoteEvent>;

const Span = z.tuple([z.number().int().nonnegative(), z.number().int().nonnegative()]);

export const SentenceEvent = z.object({
  index: z.number().int().nonnegative(),
  paragraph: z.number().int().nonnegative(),
  text: z.string(),
  citations: z.array(z.object({ n: z.number().int().positive(), spans: z.array(Span) })).min(1),
});
export type Sentence = z.infer<typeof SentenceEvent>;

export const RefusalReason = z.enum([
  "low_confidence",
  "model_declined",
  "no_supported_sentences",
  "model_unavailable",
]);
export type RefusalReason = z.infer<typeof RefusalReason>;

export const RefusalEvent = z.object({
  reason: RefusalReason,
  lookedFor: z.string(),
  nearest: z.array(Hit),
});
export type Refusal = z.infer<typeof RefusalEvent>;

export const DroppedEvent = z.object({ count: z.number().int().nonnegative() });

export const DoneEvent = z.object({
  outcome: z.enum(["answered", "refused"]),
  model: z.string().nullable(),
  latencyMs: z.number(),
});

export const ErrorEvent = z.object({ code: z.string(), message: z.string() });

export type AskEvent =
  | { type: "meta"; data: z.infer<typeof MetaEvent> }
  | { type: "note"; data: Note }
  | { type: "sentence"; data: Sentence }
  | { type: "refusal"; data: Refusal }
  | { type: "dropped"; data: z.infer<typeof DroppedEvent> }
  | { type: "done"; data: z.infer<typeof DoneEvent> }
  | { type: "error"; data: z.infer<typeof ErrorEvent> };

const PARSERS = {
  meta: MetaEvent,
  note: NoteEvent,
  sentence: SentenceEvent,
  refusal: RefusalEvent,
  dropped: DroppedEvent,
  done: DoneEvent,
  error: ErrorEvent,
} as const;

/** One SSE frame as a typed event, or null for anything unknown or malformed. */
export function parseEvent(name: string, raw: string): AskEvent | null {
  if (!Object.hasOwn(PARSERS, name)) return null;
  let json: unknown;
  try {
    json = JSON.parse(raw);
  } catch {
    return null;
  }
  const parsed = PARSERS[name as keyof typeof PARSERS].safeParse(json);
  return parsed.success ? ({ type: name, data: parsed.data } as AskEvent) : null;
}

export const Passage = z.object({
  id: z.string(),
  source: z.enum(["handbook", "upload"]),
  title: z.string(),
  headingPath: z.array(z.string()),
  url: z.string().nullable(),
  page: z.number().int().nullable(),
  licence: z.string().nullable(),
  text: z.string(),
  before: z.string(),
  after: z.string(),
});
export type Passage = z.infer<typeof Passage>;

export const ApiError = z.object({
  error: z.object({ code: z.string(), message: z.string() }),
});

export const SessionState = z.object({
  sessionId: z.string(),
  filename: z.string(),
  status: z.enum(["processing", "ready", "failed"]),
  pageCount: z.number().int(),
  pagesRead: z.number().int(),
  skippedPages: z.number().int(),
  chunkCount: z.number().int(),
  chunksEmbedded: z.number().int(),
  error: z.string().nullable(),
  expiresAt: z.string(),
});
export type SessionState = z.infer<typeof SessionState>;

export const SessionCreated = SessionState.extend({ token: z.string().min(20) });

export const HandoffCreated = z.object({ id: z.string(), status: z.string() });
