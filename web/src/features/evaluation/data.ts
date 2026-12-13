import "@/lib/zod";
import { z } from "zod";

import raw from "@/content/eval-results.json";

const Question = z.object({
  id: z.string(),
  question: z.string(),
  expect: z.enum(["answer", "refuse"]),
  bestSimilarity: z.number().nullable(),
  passedGate: z.boolean(),
  hitRank: z.number().int().nullable(),
  outcome: z.enum(["answered", "refused"]).nullable(),
  reason: z.string().nullable(),
  answer: z.string().nullable(),
  sentences: z.number().int(),
  supported: z.number().int(),
  dropped: z.number().int(),
  citesExpectedPage: z.boolean().nullable(),
  factFound: z.boolean().nullable(),
  correct: z.boolean(),
});
export type EvalQuestion = z.infer<typeof Question>;

const share = z.number().min(0).max(1).nullable();

const Results = z.object({
  generatedAt: z.string(),
  mode: z.enum(["retrieval", "full"]),
  model: z.string().nullable(),
  embeddingModel: z.string(),
  supportMin: z.number(),
  corpus: z.object({ ref: z.string().nullable(), documents: z.number().int(), passages: z.number().int() }),
  metrics: z.object({
    questions: z.number().int(),
    answerable: z.number().int(),
    unanswerable: z.number().int(),
    retrievalHitAt1: share,
    retrievalHitAt6: share,
    gatePassedAnswerable: share,
    gateBlockedUnanswerable: share,
    correct: share,
    threshold: z.number(),
    correctRefusals: share.optional(),
    falseRefusals: share.optional(),
    citationSupport: share.optional(),
    citesExpectedPage: share.optional(),
    factFound: share.optional(),
    sentencesKept: z.number().int().optional(),
    sentencesDropped: z.number().int().optional(),
    medianLatencyMs: z.number().int().nullable().optional(),
  }),
  questions: z.array(Question),
});
export type EvalResults = z.infer<typeof Results>;

/** The committed results file, checked at build time: a malformed file fails the build. */
export const results: EvalResults = Results.parse(raw);

/** On the wrong side of the confidence gate: refused when it should answer, or the reverse. */
export function wrongSide(question: EvalQuestion): boolean {
  return question.expect === "answer" ? !question.passedGate : question.passedGate;
}

export function countWhere(questions: EvalQuestion[], test: (q: EvalQuestion) => boolean): number {
  return questions.reduce((sum, q) => sum + (test(q) ? 1 : 0), 0);
}
