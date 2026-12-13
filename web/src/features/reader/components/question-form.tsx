"use client";

import { useId, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/cn";

const MAX = 500;

type Props = {
  label: string;
  placeholder: string;
  busy: boolean;
  onAsk: (question: string) => void;
  large?: boolean;
  autoFocus?: boolean;
};

export function QuestionForm({ label, placeholder, busy, onAsk, large = false, autoFocus = false }: Props) {
  const [value, setValue] = useState("");
  const field = useRef<HTMLTextAreaElement>(null);
  const id = useId();
  const counterId = `${id}-count`;
  const question = value.trim();
  const canAsk = !busy && question.length >= 2 && /[\p{L}\p{N}]/u.test(question);

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (!canAsk) return;
    onAsk(question);
    setValue("");
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  }

  return (
    <form onSubmit={submit} className="w-full">
      <label htmlFor={id} className="mb-2 block font-sans text-sm font-medium text-ink">
        {label}
      </label>
      <div
        className={cn(
          "flex flex-col gap-3 rounded-sm border border-line bg-raised p-2 sm:flex-row sm:items-end",
          "focus-within:border-oxblood focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-oxblood",
        )}
      >
        <textarea
          ref={field}
          id={id}
          name="question"
          rows={large ? 2 : 1}
          maxLength={MAX}
          value={value}
          autoFocus={autoFocus}
          placeholder={placeholder}
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={onKeyDown}
          aria-describedby={value.length > MAX - 100 ? counterId : undefined}
          className={cn(
            "max-h-48 min-h-11 w-full flex-1 resize-none bg-transparent px-2 py-2 font-serif text-ink outline-none [field-sizing:content]",
            "placeholder:text-graphite",
            large ? "text-[1.1875rem] leading-snug" : "text-reading",
          )}
        />
        <Button type="submit" disabled={!canAsk} className="sm:mb-0.5">
          {busy ? "Answering…" : "Ask"}
        </Button>
      </div>
      {value.length > MAX - 100 ? (
        <p id={counterId} className="mt-1.5 font-sans text-xs text-graphite tabular" aria-live="polite">
          {MAX - value.length} characters left
        </p>
      ) : null}
    </form>
  );
}
