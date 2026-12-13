import "server-only";

import "@/lib/zod";
import { z } from "zod";

import { publicEnv } from "@/config/env";

/**
 * Server-only settings for the desk. When ADMIN_TOKEN is missing the desk says it is not
 * configured instead of failing.
 */
const ServerEnv = z.object({
  apiUrl: z.url(),
  adminToken: z.string().min(24).optional(),
});

export const serverEnv = ServerEnv.parse({
  apiUrl: process.env.MARGINALIA_API_URL ?? publicEnv.apiUrl,
  adminToken: process.env.ADMIN_TOKEN || undefined,
});
