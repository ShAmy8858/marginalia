import { publicEnv } from "@/config/env";

import {
  ApiError,
  HandoffCreated,
  Passage,
  SessionCreated,
  SessionState,
  parseEvent,
  type AskEvent,
} from "./schema";
import { SseParser } from "./sse";

/** A failed call, with a message written for the reader. */
export class ApiProblem extends Error {
  constructor(
    readonly code: string,
    message: string,
    readonly status = 0,
  ) {
    super(message);
    this.name = "ApiProblem";
  }
}

const OFFLINE = "The server did not answer. Check your connection and try again.";

function url(path: string): string {
  return `${publicEnv.apiUrl.replace(/\/$/, "")}${path}`;
}

function bearer(token: string | null | undefined): Record<string, string> {
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function problemFrom(response: Response): Promise<ApiProblem> {
  try {
    const parsed = ApiError.safeParse(await response.json());
    if (parsed.success) {
      return new ApiProblem(parsed.data.error.code, parsed.data.error.message, response.status);
    }
  } catch {
    // not JSON: fall through
  }
  if (response.status === 503 || response.status === 502) {
    return new ApiProblem("waking", "The server is starting. Try again in a few seconds.", response.status);
  }
  return new ApiProblem("http_error", "Something went wrong on our side. Try again.", response.status);
}

async function call(path: string, init: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(url(path), { ...init, cache: "no-store" });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiProblem("network", OFFLINE);
  }
  if (!response.ok) throw await problemFrom(response);
  return response;
}

export type HistoryTurn = { question: string; answer: string };

export type AskInput = {
  question: string;
  scope: "corpus" | "upload";
  history: HistoryTurn[];
  token?: string | null;
  signal?: AbortSignal;
};

/** POST /v1/ask and yield its events as they arrive. Unknown or malformed frames are skipped. */
export async function* ask({ question, scope, history, token, signal }: AskInput): AsyncGenerator<AskEvent> {
  const response = await call("/v1/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream", ...bearer(token) },
    body: JSON.stringify({ question, scope, history }),
    signal,
  });
  if (!response.body) throw new ApiProblem("network", OFFLINE);
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  const parser = new SseParser();
  try {
    for (;;) {
      const { value, done } = await reader.read();
      const frames = done ? parser.flush() : parser.push(value);
      for (const frame of frames) {
        const event = parseEvent(frame.event, frame.data);
        if (event) yield event;
      }
      if (done) return;
    }
  } finally {
    reader.releaseLock();
  }
}

export async function getPassage(id: string, token?: string | null, signal?: AbortSignal): Promise<Passage> {
  const response = await call(`/v1/passages/${encodeURIComponent(id)}`, { headers: bearer(token), signal });
  return Passage.parse(await response.json());
}

export async function uploadFile(file: File, signal?: AbortSignal) {
  const body = new FormData();
  body.append("file", file, file.name);
  const response = await call("/v1/sessions", { method: "POST", body, signal });
  return SessionCreated.parse(await response.json());
}

export async function currentSession(token: string, signal?: AbortSignal) {
  const response = await call("/v1/sessions/current", { headers: bearer(token), signal });
  return SessionState.parse(await response.json());
}

export async function deleteSession(token: string): Promise<void> {
  await call("/v1/sessions/current", { method: "DELETE", headers: bearer(token) });
}

export type HandoffInput = {
  questionId: string;
  email: string;
  name: string;
  note: string;
  website: string;
};

export async function sendHandoff(input: HandoffInput, idempotencyKey: string) {
  const response = await call("/v1/handoffs", {
    method: "POST",
    headers: { "Content-Type": "application/json", "Idempotency-Key": idempotencyKey },
    body: JSON.stringify(input),
  });
  return HandoffCreated.parse(await response.json());
}

/** True when the API answers its health check; false on any failure or timeout. */
export async function isAwake(timeoutMs: number): Promise<boolean> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(url("/healthz"), { cache: "no-store", signal: controller.signal });
    return response.ok;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}
