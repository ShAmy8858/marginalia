"use client";

import { useEffect, useState } from "react";

import { isAwake } from "./api";

export type Awake = { state: "checking" | "awake" | "waking" | "down"; seconds: number };

const FIRST_CHECK_MS = 2500;
const POLL_MS = 3000;
const GIVE_UP_SECONDS = 180;

/**
 * The API sleeps on its free host after a quiet spell. Check once on load; if it does not
 * answer quickly, say so and count the seconds honestly until it does.
 */
export function useAwake(): Awake {
  const [awake, setAwake] = useState<Awake>({ state: "checking", seconds: 0 });

  useEffect(() => {
    let cancelled = false;
    const started = Date.now();
    let ticker: ReturnType<typeof setInterval> | undefined;

    async function watch() {
      if (await isAwake(FIRST_CHECK_MS)) {
        if (!cancelled) setAwake({ state: "awake", seconds: 0 });
        return;
      }
      if (cancelled) return;
      setAwake({ state: "waking", seconds: Math.round((Date.now() - started) / 1000) });
      ticker = setInterval(() => {
        setAwake((current) =>
          current.state === "waking" ? { ...current, seconds: Math.round((Date.now() - started) / 1000) } : current,
        );
      }, 1000);
      while (!cancelled) {
        if (await isAwake(POLL_MS + 2000)) {
          if (!cancelled) setAwake({ state: "awake", seconds: Math.round((Date.now() - started) / 1000) });
          break;
        }
        if ((Date.now() - started) / 1000 > GIVE_UP_SECONDS) {
          if (!cancelled) setAwake((current) => ({ ...current, state: "down" }));
          break;
        }
        await new Promise((resolve) => setTimeout(resolve, POLL_MS));
      }
      clearInterval(ticker);
    }

    void watch();
    return () => {
      cancelled = true;
      clearInterval(ticker);
    };
  }, []);

  return awake;
}
