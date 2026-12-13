import type { AskEvent, Note, Refusal, Sentence } from "./schema";

export type Scope = "corpus" | "upload";
export type TurnStatus = "waiting" | "streaming" | "done" | "failed";

/** One question and everything the API has said about it so far. */
export type Turn = {
  id: string;
  question: string;
  scope: Scope;
  status: TurnStatus;
  questionId: string | null;
  lookedFor: string | null;
  notes: Note[];
  sentences: Sentence[];
  refusal: Refusal | null;
  dropped: number;
  error: { code: string; message: string } | null;
  outcome: "answered" | "refused" | null;
};

export function newTurn(id: string, question: string, scope: Scope): Turn {
  return {
    id,
    question,
    scope,
    status: "waiting",
    questionId: null,
    lookedFor: null,
    notes: [],
    sentences: [],
    refusal: null,
    dropped: 0,
    error: null,
    outcome: null,
  };
}

export function applyEvent(turn: Turn, event: AskEvent): Turn {
  switch (event.type) {
    case "meta":
      return { ...turn, status: "streaming", questionId: event.data.questionId, lookedFor: event.data.lookedFor };
    case "note":
      if (turn.notes.some((note) => note.n === event.data.n)) return turn;
      return { ...turn, notes: [...turn.notes, event.data].sort((a, b) => a.n - b.n) };
    case "sentence":
      // A sentence may only cite notes the reader already has; the API guarantees the order,
      // and a sentence that breaks it is not shown.
      if (!event.data.citations.every((c) => turn.notes.some((note) => note.n === c.n))) return turn;
      return { ...turn, status: "streaming", sentences: [...turn.sentences, event.data] };
    case "refusal":
      return { ...turn, refusal: event.data };
    case "dropped":
      return { ...turn, dropped: event.data.count };
    case "error":
      return { ...turn, error: event.data };
    case "done":
      return { ...turn, status: "done", outcome: event.data.outcome };
  }
}

/** The stream ended badly: keep what was shown, say what happened. */
export function failTurn(turn: Turn, error: { code: string; message: string }): Turn {
  return { ...turn, status: "failed", error };
}

/** Sentences grouped into the paragraphs the model wrote. */
export function paragraphs(sentences: Sentence[]): Sentence[][] {
  const groups: Sentence[][] = [];
  let current = -1;
  for (const sentence of sentences) {
    if (sentence.paragraph !== current || groups.length === 0) {
      groups.push([]);
      current = sentence.paragraph;
    }
    groups[groups.length - 1]!.push(sentence);
  }
  return groups;
}

/** The answer as plain text, for the follow-up history the API rewrites from. */
export function answerText(turn: Turn): string {
  if (turn.sentences.length) return turn.sentences.map((s) => s.text).join(" ").slice(0, 4000);
  if (turn.refusal) return "The handbook does not answer this.";
  return "";
}

/** Notes in the order they are cited, with the sentence that first cites each one. */
export function firstCitations(sentences: Sentence[]): Map<number, number> {
  const first = new Map<number, number>();
  for (const sentence of sentences) {
    for (const citation of sentence.citations) {
      if (!first.has(citation.n)) first.set(citation.n, sentence.index);
    }
  }
  return first;
}
