import { randomBytes } from "node:crypto";

import { defineConfig, devices } from "@playwright/test";

import { E2E_DESK } from "./tests/e2e/helpers";

/**
 * End-to-end runs build the site and start the real API on the fixture handbook pages, with
 * the hash embedder, the extractive stand-in model and the in-memory store: no database, no
 * network, no keys. Ports differ from `pnpm dev` so a running dev setup is not disturbed.
 */
const API_PORT = 8010;
const WEB_PORT = 3010;
const API_URL = `http://localhost:${API_PORT}`;
const WEB_URL = `http://localhost:${WEB_PORT}`;

// Fresh for every run and only known to the two servers started below.
const ADMIN_TOKEN = randomBytes(32).toString("base64url");

const next = "node ./node_modules/next/dist/bin/next";

// Locally, PW_CHANNEL=chrome runs the suite in an installed Google Chrome instead of
// Playwright's own Chromium build. CI leaves it unset.
const channel = process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {};

export default defineConfig({
  testDir: "tests/e2e",
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: { baseURL: WEB_URL, trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], ...channel, viewport: { width: 1440, height: 900 } } },
    { name: "phone", use: { ...devices["Pixel 7"], ...channel }, testIgnore: /desk\.spec/ },
  ],
  webServer: [
    {
      command: "node tests/e2e/start-api.mjs",
      url: `${API_URL}/readyz`,
      timeout: 180_000,
      reuseExistingServer: false,
      env: {
        E2E_API_PORT: String(API_PORT),
        ENVIRONMENT: "test",
        DATABASE_URL: "",
        SNAPSHOT_PATH: "var/e2e-snapshot",
        EMBEDDER: "hash",
        LLM_PROVIDER: "fake",
        MIN_SIMILARITY: "0.25",
        WEB_ORIGINS: WEB_URL,
        PUBLIC_WEB_URL: WEB_URL,
        ADMIN_TOKEN,
        MAINTENANCE_TOKEN: randomBytes(32).toString("base64url"),
        GROQ_API_KEY: "",
        GEMINI_API_KEY: "",
        RESEND_API_KEY: "",
        UPSTASH_REDIS_REST_URL: "",
        ASK_PER_MINUTE: "600",
        ASK_PER_DAY: "10000",
        UPLOAD_PER_HOUR: "100",
        HANDOFF_PER_HOUR: "100",
      },
    },
    {
      command: `${next} build && ${next} start --port ${WEB_PORT}`,
      url: WEB_URL,
      timeout: 300_000,
      reuseExistingServer: false,
      env: {
        NEXT_DIST_DIR: ".next-e2e",
        NEXT_TELEMETRY_DISABLED: "1",
        NEXT_PUBLIC_API_URL: API_URL,
        NEXT_PUBLIC_SITE_URL: WEB_URL,
        MARGINALIA_API_URL: API_URL,
        ADMIN_TOKEN,
        DESK_USER: E2E_DESK.username,
        DESK_PASSWORD: E2E_DESK.password,
      },
    },
  ],
});
