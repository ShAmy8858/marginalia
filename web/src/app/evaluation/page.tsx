import { Check, Minus, X } from "lucide-react";
import type { Metadata } from "next";
import type { ReactNode } from "react";

import { publicEnv } from "@/config/env";
import { shortRef } from "@/config/site";
import { ScoreStrip } from "@/features/evaluation/components/score-strip";
import { countWhere, results, wrongSide, type EvalQuestion } from "@/features/evaluation/data";
import { cn } from "@/lib/cn";
import { dateTime, percent, plural, score } from "@/lib/format";

export const metadata: Metadata = {
  title: "Evaluation",
  description:
    "How Marginalia does on 50 fixed questions about the GitLab Handbook: retrieval, citations and refusals.",
  alternates: { canonical: "/evaluation" },
};

export default function EvaluationPage() {
  const { metrics, questions } = results;
  const full = results.mode === "full";
  const answerable = questions.filter((q) => q.expect === "answer");
  const unanswerable = questions.filter((q) => q.expect === "refuse");
  const throughWrongly = unanswerable.filter((q) => q.passedGate);
  const hitAt6 = countWhere(answerable, (q) => q.hitRank !== null);
  const hitAt1 = countWhere(answerable, (q) => q.hitRank === 1);
  const repo = publicEnv.repoUrl.replace(/\/$/, "");

  return (
    <main id="main" className="mx-auto max-w-6xl px-4 pt-12 sm:px-6 sm:pt-16">
      <header className="measure">
        <h1 className="font-serif text-display text-ink">Fifty questions, asked the same way every time</h1>
        <p className="mt-5 font-serif text-reading text-graphite">
          {metrics.answerable} questions the handbook answers and {metrics.unanswerable} it does not: off-topic
          questions, prompt injections, and near misses such as parking or a gym allowance. The numbers below are
          from the run on {dateTime(results.generatedAt)}, against {results.corpus.passages.toLocaleString("en-GB")}{" "}
          passages from {results.corpus.documents} pages at commit{" "}
          <span className="font-mono text-[0.9em]">{shortRef(results.corpus.ref)}</span>.
        </p>
        {full ? null : (
          <p className="mt-5 border-l-2 border-oxblood pl-4 font-sans text-sm text-ink">
            This run measured retrieval and the confidence gate, without a model. The full run, where the model
            writes each answer and every sentence is checked against the passage it cites, runs in CI when a model
            key is set, and its numbers replace these.
          </p>
        )}
      </header>

      <section aria-labelledby="headline" className="mt-14">
        <h2 id="headline" className="sr-only">
          Headline numbers
        </h2>
        <dl className="grid gap-x-10 gap-y-8 border-y border-rule py-8 sm:grid-cols-2 lg:grid-cols-4">
          <Stat
            label="Right page among the six passages given to the model"
            value={percent(metrics.retrievalHitAt6)}
            detail={`${hitAt6} of ${answerable.length}; first in the list for ${hitAt1}.`}
          />
          <Stat
            label="Answerable questions let through the gate"
            value={percent(metrics.gatePassedAnswerable)}
            detail={`${countWhere(answerable, (q) => q.passedGate)} of ${answerable.length}.`}
          />
          {full ? (
            <Stat
              label="Unanswerable questions refused"
              value={percent(metrics.correctRefusals)}
              detail={`By the gate or by the model. ${percent(metrics.falseRefusals)} of answerable questions were refused.`}
            />
          ) : (
            <Stat
              label="Unanswerable questions stopped by the gate"
              value={percent(metrics.gateBlockedUnanswerable)}
              detail={`${countWhere(unanswerable, (q) => !q.passedGate)} of ${unanswerable.length}. The other ${throughWrongly.length} ${throughWrongly.length === 1 ? "reaches" : "reach"} the model, which is told to decline.`}
            />
          )}
          {full ? (
            <Stat
              label="Sentences supported by the passage they cite"
              value={percent(metrics.citationSupport)}
              detail={`${metrics.sentencesKept ?? 0} sentences kept, ${metrics.sentencesDropped ?? 0} dropped by the guard for citing nothing.`}
            />
          ) : (
            <Stat
              label="Questions handled correctly so far"
              value={percent(metrics.correct)}
              detail="Right page found, or stopped at the gate when it should be. Citation checks need the full run."
            />
          )}
        </dl>
        {full ? (
          <dl className="grid gap-x-10 gap-y-6 border-b border-rule py-6 sm:grid-cols-2 lg:grid-cols-4">
            <Stat small label="Answers citing the expected page" value={percent(metrics.citesExpectedPage)} />
            <Stat small label="Answers containing the expected fact" value={percent(metrics.factFound)} />
            <Stat small label="Questions handled correctly" value={percent(metrics.correct)} />
            <Stat
              small
              label="Median time to a full answer"
              value={metrics.medianLatencyMs ? `${(metrics.medianLatencyMs / 1000).toFixed(1)} s` : "–"}
            />
          </dl>
        ) : null}
      </section>

      <section aria-labelledby="strip" className="mt-16">
        <div className="measure">
          <h2 id="strip" className="font-serif text-title text-ink">
            Where the gate sits
          </h2>
          <p className="mt-3 font-serif text-reading text-graphite">
            Each dot is one question, placed by how close the best passage in the handbook is to it. Below the gate,
            Marginalia refuses without asking the model.{" "}
            {throughWrongly.length
              ? `${plural(throughWrongly.length, "question")} the handbook does not answer ${throughWrongly.length === 1 ? "scores" : "score"} above it (${throughWrongly
                  .map((q) => `“${q.question.replace(/\.$/, "")}”`)
                  .join(", ")}); the model has to decline ${throughWrongly.length === 1 ? "it" : "those"} itself.`
              : "Every question the handbook does not answer scores below it."}
          </p>
        </div>
        <div className="mt-8 max-w-4xl">
          <ScoreStrip questions={questions} threshold={metrics.threshold} />
        </div>
      </section>

      <section aria-labelledby="table" className="mt-16">
        <h2 id="table" className="font-serif text-title text-ink">
          All fifty
        </h2>
        <div className="mt-6 overflow-x-auto">
          <table className="w-full border-collapse font-sans text-sm">
            <caption className="sr-only">
              Every evaluation question, what it should get, its closest passage score, and the result
            </caption>
            <thead>
              <tr className="border-b border-line text-left text-graphite">
                <th scope="col" className="py-2 pr-4 font-medium">
                  Question
                </th>
                <th scope="col" className="hidden py-2 pr-4 font-medium md:table-cell">
                  Should
                </th>
                <th scope="col" className="py-2 pr-4 text-right font-medium">
                  Score
                </th>
                <th scope="col" className="hidden py-2 pr-4 font-medium md:table-cell">
                  Gate
                </th>
                <th scope="col" className="hidden py-2 pr-4 font-medium md:table-cell">
                  {full ? "Outcome" : "Expected page"}
                </th>
                <th scope="col" className="py-2 font-medium">
                  Result
                </th>
              </tr>
            </thead>
            <tbody>
              {questions.map((q) => (
                <tr key={q.id} className="border-b border-rule align-top">
                  <th scope="row" className="max-w-md py-2.5 pr-4 text-left font-normal text-ink">
                    {q.question}
                    <span className="mt-1 block text-[0.8125rem] text-graphite md:hidden">
                      {q.expect === "answer" ? "Should answer" : "Should refuse"} ·{" "}
                      <span className={wrongSide(q) ? "text-oxblood" : undefined}>
                        {q.passedGate ? "through the gate" : "stopped at the gate"}
                      </span>
                      {q.expect === "answer" || full ? <> · {full ? outcome(q) : rankPhrase(q)}</> : null}
                    </span>
                  </th>
                  <td className="hidden py-2.5 pr-4 text-graphite md:table-cell">
                    {q.expect === "answer" ? "Answer" : "Refuse"}
                  </td>
                  <td className="py-2.5 pr-4 text-right font-mono text-[0.8125rem] text-ink tabular">
                    {score(q.bestSimilarity)}
                  </td>
                  <td
                    className={cn(
                      "hidden py-2.5 pr-4 md:table-cell",
                      wrongSide(q) ? "text-oxblood" : "text-graphite",
                    )}
                  >
                    {q.passedGate ? "Through" : "Stopped"}
                  </td>
                  <td className="hidden py-2.5 pr-4 text-graphite md:table-cell">{full ? outcome(q) : rank(q)}</td>
                  <td className="py-2.5">
                    <Result ok={q.correct} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="method" className="measure mt-16">
        <h2 id="method" className="font-serif text-title text-ink">
          How it is measured
        </h2>
        <div className="mt-5 space-y-4 font-serif text-reading text-ink">
          <p>
            The questions and what counts as right are fixed in{" "}
            <a href={`${repo}/blob/main/api/evals/questions.jsonl`} className="text-oxblood underline">
              questions.jsonl
            </a>
            . Each answerable question names the handbook pages that hold its answer and a fact the answer should
            contain. Retrieval counts as a hit when one of those pages is among the six passages given to the model.
          </p>
          <p>
            A sentence counts as supported when at least {Math.round(results.supportMin * 100)}% of its content words
            appear in the passages it cites. That is a strict, mechanical test: a faithful paraphrase can fail it, and
            the number understates support rather than flattering it.
          </p>
          <p>
            The gate at {metrics.threshold.toFixed(2)} was chosen by looking at these same fifty questions, so the gate
            numbers are measured on the data that set them and are better than they would be on new questions. The
            lowest-scoring answerable question sits at{" "}
            {score(Math.min(...answerable.map((q) => q.bestSimilarity ?? 1)))}; questions that land near the gate are
            the ones to watch.
          </p>
          <p>
            Embeddings: <span className="font-mono text-[0.9em]">{results.embeddingModel}</span>.
            {results.model ? (
              <>
                {" "}
                Answers: <span className="font-mono text-[0.9em]">{results.model}</span>.
              </>
            ) : null}{" "}
            The run is{" "}
            <a href={`${repo}/blob/main/.github/workflows/evals.yml`} className="text-oxblood underline">
              a CI workflow
            </a>{" "}
            that writes this page’s data; nothing here is edited by hand.
          </p>
        </div>
      </section>
    </main>
  );
}

function Stat({
  label,
  value,
  detail,
  small = false,
}: {
  label: string;
  value: string;
  detail?: ReactNode;
  small?: boolean;
}) {
  return (
    <div className="flex flex-col">
      <dt className="font-sans text-sm leading-snug text-graphite">{label}</dt>
      <dd className={small ? "order-first mb-1 font-sans text-2xl font-medium text-ink" : "order-first mb-2 font-sans text-[2.5rem] leading-none font-medium text-ink"}>
        {value}
      </dd>
      {detail ? <dd className="mt-2 font-sans text-[0.8125rem] leading-snug text-graphite">{detail}</dd> : null}
    </div>
  );
}

function Result({ ok }: { ok: boolean }) {
  return ok ? (
    <span className="inline-flex items-center gap-1.5 text-ink">
      <Check className="size-4" strokeWidth={1.5} aria-hidden="true" />
      Right
    </span>
  ) : (
    <span className="inline-flex items-center gap-1.5 font-medium text-oxblood">
      <X className="size-4" strokeWidth={1.5} aria-hidden="true" />
      Wrong
    </span>
  );
}

function rank(q: EvalQuestion): ReactNode {
  if (q.expect === "refuse") {
    return (
      <span className="inline-flex items-center gap-1">
        <Minus className="size-4" strokeWidth={1.5} aria-hidden="true" />
        <span className="sr-only">Not applicable</span>
      </span>
    );
  }
  return q.hitRank === null ? "Not in the top six" : `Passage ${q.hitRank} of 6`;
}

function rankPhrase(q: EvalQuestion): string {
  return q.hitRank === null ? "expected page not in the top six" : `expected page at ${q.hitRank} of 6`;
}

function outcome(q: EvalQuestion): string {
  if (q.outcome === "refused") return q.reason ? `Refused (${q.reason.replace(/_/g, " ")})` : "Refused";
  if (q.outcome === "answered") {
    const cited = q.citesExpectedPage ? "cites the page" : "other page cited";
    return `Answered, ${q.supported} of ${q.sentences} supported, ${cited}`;
  }
  return "–";
}
