import "@/lib/zod";
import { z } from "zod";

/**
 * Values the browser may see. Next.js inlines NEXT_PUBLIC_* at build time, so each one is
 * read by its literal name. Local defaults let `pnpm dev` run without an env file.
 */
const PublicEnv = z.object({
  apiUrl: z.url(),
  siteUrl: z.url(),
  repoUrl: z.url(),
});

export const publicEnv = PublicEnv.parse({
  apiUrl: process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000",
  siteUrl: process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000",
  repoUrl: process.env.NEXT_PUBLIC_REPO_URL ?? "https://github.com/ShAmy8858/marginalia",
});

export type PublicEnv = z.infer<typeof PublicEnv>;
