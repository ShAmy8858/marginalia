// Starts the API for the end-to-end run: the fixture handbook pages are ingested into a fresh
// in-memory snapshot with the hash embedder, then the server starts on it. No database, no
// model key, no network. Playwright passes the environment (playwright.config.ts) and stops it.
import { spawn, spawnSync } from "node:child_process";
import { rmSync } from "node:fs";
import { fileURLToPath } from "node:url";

const apiDir = fileURLToPath(new URL("../../../api/", import.meta.url));
const shell = process.platform === "win32";
const port = process.env.E2E_API_PORT ?? "8010";

rmSync(`${apiDir}var/e2e-snapshot`, { recursive: true, force: true });

const ingest = spawnSync(
  "uv",
  ["run", "python", "-m", "marginalia.ingest", "--folder", "tests/fixtures/handbook", "--ref", "fixture"],
  { cwd: apiDir, stdio: "inherit", shell },
);
if (ingest.status !== 0) process.exit(ingest.status ?? 1);

const server = spawn("uv", ["run", "python", "-m", "marginalia.serve", "--port", port], {
  cwd: apiDir,
  stdio: "inherit",
  shell,
});
for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => server.kill(signal));
server.on("exit", (code) => process.exit(code ?? 0));
