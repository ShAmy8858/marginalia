import "server-only";

import "@/lib/zod";
import { z } from "zod";

import { serverEnv } from "@/config/server-env";

const Nearest = z.object({
  passageId: z.string(),
  title: z.string(),
  headingPath: z.array(z.string()),
  url: z.string().nullable(),
});

const Unanswered = z.object({
  id: z.string(),
  question: z.string(),
  lookedFor: z.string(),
  reason: z.string().nullable(),
  topScore: z.number().nullable(),
  nearest: z.array(Nearest),
  createdAt: z.string(),
});
export type Unanswered = z.infer<typeof Unanswered>;

const Handoff = z.object({
  id: z.string(),
  questionId: z.string(),
  email: z.string(),
  name: z.string().nullable(),
  note: z.string().nullable(),
  status: z.string(),
  attempts: z.number().int(),
  createdAt: z.string(),
  sentAt: z.string().nullable(),
});
export type Handoff = z.infer<typeof Handoff>;

const UnansweredPage = z.object({ items: z.array(Unanswered), nextCursor: z.string().nullable() });
const HandoffPage = z.object({ items: z.array(Handoff), nextCursor: z.string().nullable() });

export type DeskResult<T> = { ok: true; page: T } | { ok: false; message: string };

const CURSOR = /^[A-Za-z0-9_\-=.:]{1,200}$/;

/** A cursor from the address bar, or nothing if it is not one the API could have issued. */
export function cleanCursor(value: string | string[] | undefined): string | null {
  return typeof value === "string" && CURSOR.test(value) ? value : null;
}

async function load<T>(path: string, cursor: string | null, schema: z.ZodType<T>): Promise<DeskResult<T>> {
  if (!serverEnv.adminToken) return { ok: false, message: "ADMIN_TOKEN is not set, so the desk cannot read the log." };
  const query = new URLSearchParams({ limit: "25" });
  if (cursor) query.set("cursor", cursor);
  try {
    const response = await fetch(`${serverEnv.apiUrl.replace(/\/$/, "")}${path}?${query.toString()}`, {
      headers: { Authorization: `Bearer ${serverEnv.adminToken}` },
      cache: "no-store",
      signal: AbortSignal.timeout(15_000),
    });
    if (response.status === 401 || response.status === 404) {
      return { ok: false, message: "The API refused the admin token. Check that both sides have the same value." };
    }
    if (!response.ok) return { ok: false, message: `The API answered ${response.status}.` };
    const parsed = schema.safeParse(await response.json());
    return parsed.success ? { ok: true, page: parsed.data } : { ok: false, message: "The API sent an unexpected reply." };
  } catch {
    return { ok: false, message: "The API did not answer. It may be waking up; reload in a minute." };
  }
}

export function unanswered(cursor: string | null) {
  return load("/v1/desk/unanswered", cursor, UnansweredPage);
}

export function handoffs(cursor: string | null) {
  return load("/v1/desk/handoffs", cursor, HandoffPage);
}
