"use client";

import { ArrowUpRight } from "lucide-react";

import { sectionOf } from "@/lib/format";

import type { Refusal } from "../schema";
import { HandoffForm } from "./handoff-form";

const WHY: Record<Refusal["reason"], string> = {
  low_confidence: "No passage came close enough to the question to answer it.",
  model_declined: "The closest passages do not contain the answer.",
  no_supported_sentences:
    "The model wrote an answer, but none of its sentences could be tied to a passage, so none of it is shown.",
  model_unavailable: "The answering model is unavailable right now, so nothing was written.",
};

type Props = {
  refusal: Refusal;
  scope: "corpus" | "upload";
  questionId: string | null;
};

/** No answer: what was searched for, why nothing was said, where to look next, and a person. */
export function RefusalView({ refusal, scope, questionId }: Props) {
  const source = scope === "upload" ? "your file" : "the handbook";
  return (
    <section aria-label="No answer" className="space-y-8">
      <div className="space-y-3 font-serif text-reading text-ink lg:text-reading-lg">
        <p>
          I looked in {source} for <q>{refusal.lookedFor}</q> and did not find an answer.{" "}
          {WHY[refusal.reason]}
        </p>
      </div>

      {refusal.nearest.length ? (
        <div>
          <h3 className="font-sans text-sm font-medium text-ink">Nearest pages</h3>
          <ul className="mt-3 divide-y divide-rule border-y border-rule">
            {refusal.nearest.map((hit) => (
              <li key={hit.passageId} className="py-3">
                {hit.url ? (
                  <a
                    href={hit.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="group inline-flex items-start gap-1 font-sans text-[0.9375rem] font-medium text-ink"
                  >
                    <span className="group-hover:underline">{hit.title}</span>
                    <ArrowUpRight className="mt-1 size-4 shrink-0 text-oxblood" strokeWidth={1.5} aria-hidden="true" />
                    <span className="sr-only">(opens in a new tab)</span>
                  </a>
                ) : (
                  <span className="font-sans text-[0.9375rem] font-medium text-ink">{hit.title}</span>
                )}
                <p className="mt-0.5 font-sans text-[0.8125rem] text-graphite">
                  {hit.page !== null ? `Page ${hit.page}` : sectionOf(hit.headingPath)}
                </p>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {scope === "corpus" && questionId ? (
        <div>
          <h3 className="font-sans text-sm font-medium text-ink">Ask a person instead</h3>
          <p className="mt-1.5 mb-4 max-w-md font-sans text-sm text-graphite">
            Your question and the passages Marginalia found go to a person, who replies by email.
          </p>
          <HandoffForm questionId={questionId} />
        </div>
      ) : scope === "upload" ? (
        <p className="font-sans text-sm text-graphite">
          Questions about your own file are not stored, so they cannot be passed to a person.
        </p>
      ) : null}
    </section>
  );
}
