"use client";

import { FileText, Upload } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState, type DragEvent } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/cn";
import { clockTime, minutesLeft, plural } from "@/lib/format";
import { ApiProblem, currentSession, deleteSession, uploadFile } from "@/features/reader/api";
import { Reader } from "@/features/reader/components/reader";
import type { SessionState } from "@/features/reader/schema";

import { clearUpload, loadUpload, saveUpload } from "../storage";

// The API's cap, which sits under Vercel's 4.5 MB limit on a function's request body.
const MAX_BYTES = 4 * 1024 * 1024;
const POLL_MS = 1200;
const TICK_MS = 15_000;

type View =
  | { kind: "loading" }
  | { kind: "empty"; message?: string; tone?: "error" | "info" }
  | { kind: "uploading"; filename: string; size: number }
  | { kind: "session"; token: string; session: SessionState };

function megabytes(bytes: number): string {
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** Upload a PDF, watch it being read, ask about it, and delete it. Nothing survives the hour. */
export function UploadPanel() {
  const [view, setView] = useState<View>({ kind: "loading" });
  const [dragging, setDragging] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const [problem, setProblem] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const inputId = useId();
  const hintId = `${inputId}-hint`;

  const forget = useCallback((message?: string, tone: "error" | "info" = "info") => {
    clearUpload();
    setView({ kind: "empty", message, tone });
  }, []);

  // A file uploaded earlier in this tab is still here until it expires.
  useEffect(() => {
    const stored = loadUpload();
    if (!stored) {
      setView({ kind: "empty" });
      return;
    }
    const controller = new AbortController();
    currentSession(stored.token, controller.signal)
      .then((session) => setView({ kind: "session", token: stored.token, session }))
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof ApiProblem && error.status === 404) forget();
        else setView({ kind: "empty", message: error instanceof Error ? error.message : undefined, tone: "error" });
      });
    return () => controller.abort();
  }, [forget]);

  const token = view.kind === "session" ? view.token : null;
  const status = view.kind === "session" ? view.session.status : null;

  // While the file is being read, show real progress.
  useEffect(() => {
    if (!token || status !== "processing") return;
    let cancelled = false;
    const timer = setInterval(() => {
      currentSession(token)
        .then((session) => {
          if (!cancelled) setView({ kind: "session", token, session });
        })
        .catch((error: unknown) => {
          if (cancelled) return;
          if (error instanceof ApiProblem && error.status === 404) forget("Your file is no longer available.");
        });
    }, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [token, status, forget]);

  // The countdown, and the moment the hour is up.
  const expiresAt = view.kind === "session" ? view.session.expiresAt : null;
  useEffect(() => {
    if (!expiresAt) return;
    const tick = () => {
      const current = Date.now();
      setNow(current);
      if (Date.parse(expiresAt) <= current) {
        forget(`Your file was deleted at ${clockTime(expiresAt)}, an hour after you uploaded it.`);
      }
    };
    tick();
    const timer = setInterval(tick, TICK_MS);
    return () => clearInterval(timer);
  }, [expiresAt, forget]);

  async function send(file: File) {
    if (!file.name.toLowerCase().endsWith(".pdf") && file.type !== "application/pdf") {
      setView({ kind: "empty", message: `${file.name} is not a PDF. Choose a .pdf file.`, tone: "error" });
      return;
    }
    if (file.size > MAX_BYTES) {
      setView({
        kind: "empty",
        message: `${file.name} is ${megabytes(file.size)}. The limit is 4 MB.`,
        tone: "error",
      });
      return;
    }
    setView({ kind: "uploading", filename: file.name, size: file.size });
    try {
      const created = await uploadFile(file);
      saveUpload({ token: created.token, expiresAt: created.expiresAt, filename: created.filename });
      setView({ kind: "session", token: created.token, session: created });
    } catch (error) {
      setView({
        kind: "empty",
        message: error instanceof ApiProblem ? error.message : "The upload failed. Try again.",
        tone: "error",
      });
    } finally {
      if (input.current) input.current.value = "";
    }
  }

  async function remove() {
    if (view.kind !== "session") return;
    setProblem(null);
    try {
      await deleteSession(view.token);
    } catch (error) {
      // Already gone is the outcome we wanted.
      if (!(error instanceof ApiProblem && error.status === 404)) {
        setProblem(error instanceof ApiProblem ? error.message : "It could not be deleted. Try again.");
        return;
      }
    }
    forget("Deleted. Nothing from your file is kept.");
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files[0];
    if (file) void send(file);
  }

  if (view.kind === "loading") {
    return (
      <p className="font-sans text-sm text-graphite" role="status">
        Checking for a file you uploaded in this tab…
      </p>
    );
  }

  if (view.kind === "empty" || view.kind === "uploading") {
    const uploading = view.kind === "uploading";
    return (
      <div className="measure space-y-4">
        <div
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          className={cn(
            "flex flex-col items-start gap-4 rounded-sm border border-dashed border-line px-5 py-6 sm:flex-row sm:items-center",
            "transition-colors duration-(--dur-hover)",
            dragging && "border-oxblood bg-raised",
          )}
        >
          <div className="flex-1 font-sans text-sm text-graphite">
            <p className="text-ink">
              {uploading ? (
                <span role="status">
                  Uploading {view.filename} ({megabytes(view.size)})…
                </span>
              ) : (
                "Drop a PDF here, or choose one."
              )}
            </p>
            <p id={hintId} className="mt-1">
              Up to 4 MB, with text you can select. A scanned PDF is only pictures of pages, so there is nothing to read.
            </p>
          </div>
          <input
            ref={input}
            id={inputId}
            type="file"
            accept="application/pdf,.pdf"
            className="sr-only"
            // The button below is the way in; the input itself stays out of the tab order.
            tabIndex={-1}
            aria-label="PDF to upload"
            aria-describedby={hintId}
            disabled={uploading}
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) void send(file);
            }}
          />
          <Button onClick={() => input.current?.click()} disabled={uploading}>
            <Upload className="size-4" strokeWidth={1.5} aria-hidden="true" />
            Upload PDF
          </Button>
        </div>
        {view.kind === "empty" && view.message ? (
          <p
            className={cn("font-sans text-sm", view.tone === "error" ? "text-oxblood" : "text-ink")}
            role={view.tone === "error" ? "alert" : "status"}
          >
            {view.message}
          </p>
        ) : null}
      </div>
    );
  }

  const { session } = view;
  return (
    <div className="space-y-12">
      <section aria-label="Your file" className="measure border-y border-rule py-5 font-sans text-sm">
        <div className="flex flex-wrap items-start gap-x-6 gap-y-4">
          <div className="flex min-w-0 flex-1 gap-3">
            <FileText className="mt-0.5 size-4 shrink-0 text-graphite" strokeWidth={1.5} aria-hidden="true" />
            <div className="min-w-0">
              <p className="truncate font-medium text-ink">{session.filename}</p>
              <SessionStatus session={session} />
              <p className="mt-1 text-graphite">
                Deleted at {clockTime(session.expiresAt)}, in {minutesLeft(session.expiresAt, now)}.
              </p>
            </div>
          </div>
          <Button variant="secondary" size="sm" onClick={remove}>
            Delete my file now
          </Button>
        </div>
        {problem ? (
          <p className="mt-3 text-oxblood" role="alert">
            {problem}
          </p>
        ) : null}
      </section>

      {session.status === "ready" ? (
        <Reader
          scope="upload"
          token={view.token}
          label={`Ask about ${session.filename}`}
          placeholder="For example: what does it say about notice periods?"
        />
      ) : session.status === "failed" ? (
        <div className="measure space-y-3 font-sans text-sm">
          <p className="text-oxblood" role="alert">
            {session.error ?? "This file could not be read."}
          </p>
          <Button variant="quiet" onClick={() => forget()}>
            Upload a different file
          </Button>
        </div>
      ) : null}
    </div>
  );
}

function SessionStatus({ session }: { session: SessionState }) {
  if (session.status === "processing") {
    return (
      <p className="mt-1 text-graphite tabular" role="status">
        {session.chunkCount === 0
          ? "Reading the pages…"
          : `Indexing passages: ${session.chunksEmbedded} of ${session.chunkCount}.`}
      </p>
    );
  }
  if (session.status === "failed") return null;
  return (
    <p className="mt-1 text-graphite tabular">
      {plural(session.pageCount, "page")}, {plural(session.chunkCount, "passage")}.
      {session.skippedPages > 0
        ? ` Only the first ${plural(session.pagesRead, "page")} ${session.pagesRead === 1 ? "was" : "were"} read; the rest are past this demo’s limit.`
        : ""}
    </p>
  );
}
