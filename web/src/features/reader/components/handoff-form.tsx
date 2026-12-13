"use client";

import { useId, useRef, useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";

import { ApiProblem, sendHandoff } from "../api";

type State =
  | { kind: "idle" }
  | { kind: "sending" }
  | { kind: "done"; status: string; email: string }
  | { kind: "error"; message: string };

const EMAIL = /^[^@\s]{1,64}@[^@\s]{1,253}\.[A-Za-z]{2,63}$/;

/** "Send to a person": the stored question and what was retrieved go with it, not just the text here. */
export function HandoffForm({ questionId }: { questionId: string }) {
  const [state, setState] = useState<State>({ kind: "idle" });
  const [emailError, setEmailError] = useState<string | null>(null);
  // One key per form: a double click or a retry after a lost reply sends one email, not two.
  const key = useRef(crypto.randomUUID());
  const id = useId();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const email = String(data.get("email") ?? "").trim();
    if (!EMAIL.test(email)) {
      setEmailError("Enter an email address such as name@example.com.");
      return;
    }
    setEmailError(null);
    setState({ kind: "sending" });
    try {
      const result = await sendHandoff(
        {
          questionId,
          email,
          name: String(data.get("name") ?? ""),
          note: String(data.get("note") ?? ""),
          website: String(data.get("website") ?? ""),
        },
        key.current,
      );
      setState({ kind: "done", status: result.status, email });
    } catch (error) {
      setState({
        kind: "error",
        message: error instanceof ApiProblem ? error.message : "It could not be sent. Try again.",
      });
    }
  }

  if (state.kind === "done") {
    return (
      <p className="font-sans text-sm text-ink" role="status">
        {state.status === "sent"
          ? `Sent. A person will reply to ${state.email}.`
          : state.status === "not_configured"
            ? "Saved. Email is not set up on this demo, so your question waits on the desk for a person to read."
            : `Saved. The email did not go out on the first try and will be retried; the reply goes to ${state.email}.`}
      </p>
    );
  }

  return (
    <form onSubmit={submit} noValidate className="max-w-md space-y-4 font-sans">
      <div>
        <label htmlFor={`${id}-email`} className="block text-sm font-medium text-ink">
          Your email
        </label>
        <input
          id={`${id}-email`}
          name="email"
          type="email"
          autoComplete="email"
          required
          aria-invalid={emailError ? true : undefined}
          aria-describedby={emailError ? `${id}-email-error` : undefined}
          className="mt-1.5 h-11 w-full rounded-sm border border-line bg-raised px-3 text-ink outline-none focus:border-oxblood"
        />
        {emailError ? (
          <p id={`${id}-email-error`} className="mt-1.5 text-sm text-oxblood">
            {emailError}
          </p>
        ) : null}
      </div>
      <div>
        <label htmlFor={`${id}-name`} className="block text-sm font-medium text-ink">
          Your name <span className="font-normal text-graphite">(optional)</span>
        </label>
        <input
          id={`${id}-name`}
          name="name"
          autoComplete="name"
          maxLength={120}
          className="mt-1.5 h-11 w-full rounded-sm border border-line bg-raised px-3 text-ink outline-none focus:border-oxblood"
        />
      </div>
      <div>
        <label htmlFor={`${id}-note`} className="block text-sm font-medium text-ink">
          Anything to add <span className="font-normal text-graphite">(optional)</span>
        </label>
        <textarea
          id={`${id}-note`}
          name="note"
          rows={3}
          maxLength={1000}
          className="mt-1.5 w-full rounded-sm border border-line bg-raised px-3 py-2 text-ink outline-none focus:border-oxblood"
        />
      </div>
      {/* People never see this field; form-filling bots do. */}
      <div aria-hidden="true" className="absolute -left-[9999px] h-px w-px overflow-hidden">
        <label htmlFor={`${id}-website`}>Website</label>
        <input id={`${id}-website`} name="website" tabIndex={-1} autoComplete="off" />
      </div>
      {state.kind === "error" ? (
        <p className="text-sm text-oxblood" role="alert">
          {state.message}
        </p>
      ) : null}
      <Button type="submit" variant="secondary" disabled={state.kind === "sending"}>
        {state.kind === "sending" ? "Sending…" : "Send to a person"}
      </Button>
    </form>
  );
}
