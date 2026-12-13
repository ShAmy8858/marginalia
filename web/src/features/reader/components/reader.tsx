"use client";

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { WIDE, useMediaQuery } from "@/hooks/use-media-query";
import { plural } from "@/lib/format";

import { ApiProblem, ask, type HistoryTurn } from "../api";
import { answerText, applyEvent, failTurn, newTurn, type Scope, type Turn } from "../reducer";
import { useAwake } from "../use-awake";
import { AnswerView } from "./answer";
import { QuestionForm } from "./question-form";
import { RefusalView } from "./refusal";
import { SourceDrawer, type DrawerTarget } from "./source-drawer";
import { WakingNotice } from "./waking-notice";

type Props = {
  scope: Scope;
  token?: string | null;
  label: string;
  placeholder: string;
  starters?: readonly string[];
  /** What the reading view shows before the first question. */
  intro?: ReactNode;
  /** Shown under the first question field, before any answer. */
  afterForm?: ReactNode;
};

const HISTORY_TURNS = 3;

/** The reading view: questions, cited answers with their margin, follow-ups and the source drawer. */
export function Reader({ scope, token, label, placeholder, starters = [], intro, afterForm }: Props) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [target, setTarget] = useState<DrawerTarget | null>(null);
  const [announcement, setAnnouncement] = useState("");
  const controller = useRef<AbortController | null>(null);
  const trigger = useRef<HTMLElement | null>(null);
  const latest = useRef<HTMLDivElement>(null);
  const wide = useMediaQuery(WIDE);
  const awake = useAwake();

  const busy = turns.some((turn) => turn.status === "waiting" || turn.status === "streaming");

  useEffect(() => () => controller.current?.abort(), []);

  const update = useCallback((id: string, change: (turn: Turn) => Turn) => {
    setTurns((current) => current.map((turn) => (turn.id === id ? change(turn) : turn)));
  }, []);

  const run = useCallback(
    async (question: string) => {
      const id = crypto.randomUUID();
      const history: HistoryTurn[] = turns
        .filter((turn) => turn.status === "done")
        .slice(-HISTORY_TURNS)
        .map((turn) => ({ question: turn.question, answer: answerText(turn) }));
      setTurns((current) => [...current, newTurn(id, question, scope)]);
      setAnnouncement("");
      requestAnimationFrame(() => latest.current?.scrollIntoView({ behavior: "smooth", block: "start" }));

      controller.current?.abort();
      const abort = new AbortController();
      controller.current = abort;
      let finished: Turn | null = null;
      try {
        for await (const event of ask({ question, scope, history, token, signal: abort.signal })) {
          setTurns((current) =>
            current.map((turn) => {
              if (turn.id !== id) return turn;
              const next = applyEvent(turn, event);
              if (next.status === "done") finished = next;
              return next;
            }),
          );
        }
        if (!finished) {
          update(id, (turn) =>
            turn.status === "done"
              ? turn
              : failTurn(turn, { code: "stream_ended", message: "The answer stopped early. Ask again." }),
          );
        }
      } catch (error) {
        if (abort.signal.aborted) return;
        const message = error instanceof ApiProblem ? error.message : "Something went wrong. Ask again.";
        update(id, (turn) => failTurn(turn, { code: "failed", message }));
        setAnnouncement(message);
        return;
      }
      const done = finished as Turn | null;
      if (done) {
        setAnnouncement(
          done.outcome === "answered"
            ? `Answer ready: ${plural(done.sentences.length, "sentence")}, ${plural(done.notes.length, "source")}.`
            : "No answer was found. Nearest pages are listed.",
        );
      }
    },
    [scope, token, turns, update],
  );

  const open = useCallback((turn: Turn, n: number, from: HTMLElement) => {
    const note = turn.notes.find((item) => item.n === n);
    if (!note) return;
    trigger.current = from;
    const spans = turn.sentences.flatMap((sentence) =>
      sentence.citations.filter((citation) => citation.n === n).flatMap((citation) => citation.spans),
    );
    setTarget({ note, spans });
  }, []);

  const close = useCallback(() => {
    setTarget(null);
    // Radix returns focus to its own trigger; ours is a note or superscript, so do it by hand.
    requestAnimationFrame(() => trigger.current?.focus());
  }, []);

  const lastIndex = turns.length - 1;

  return (
    <div>
      <p className="sr-only" role="status" aria-live="polite">
        {announcement}
      </p>

      {turns.length === 0 ? (
        <div className="space-y-6">
          {intro}
          <WakingNotice awake={awake} />
          <div className="measure">
            <QuestionForm label={label} placeholder={placeholder} busy={busy} onAsk={run} large />
            {starters.length ? (
              <div className="mt-6">
                <p className="font-sans text-sm text-graphite">Or try one of these:</p>
                <ul className="mt-2 flex flex-col items-start gap-1">
                  {starters.map((starter) => (
                    <li key={starter}>
                      <button
                        type="button"
                        onClick={() => run(starter)}
                        disabled={busy}
                        className="py-1.5 text-left font-serif text-reading text-oxblood underline decoration-1 underline-offset-4 hover:decoration-2 disabled:opacity-55"
                      >
                        {starter}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
          {afterForm}
        </div>
      ) : (
        <div className="space-y-16">
          {turns.map((turn, index) => (
            <div key={turn.id} ref={index === lastIndex ? latest : undefined} className="scroll-mt-24">
              <AnswerView turn={turn} live={index === lastIndex} wide={wide} onOpen={(n, el) => open(turn, n, el)}>
                {turn.refusal ? (
                  <div className="mt-2">
                    <RefusalView refusal={turn.refusal} scope={turn.scope} questionId={turn.questionId} />
                  </div>
                ) : null}
              </AnswerView>
            </div>
          ))}

          <div className="measure space-y-4 border-t border-rule pt-8">
            <WakingNotice awake={awake} />
            <QuestionForm
              label="Ask a follow-up"
              placeholder="For example: does that include adoption?"
              busy={busy}
              onAsk={run}
            />
            <Button
              variant="quiet"
              onClick={() => {
                controller.current?.abort();
                setTurns([]);
                setAnnouncement("");
              }}
            >
              Start over with a new question
            </Button>
          </div>
        </div>
      )}

      <SourceDrawer target={target} token={token} wide={wide} onClose={close} />
    </div>
  );
}
