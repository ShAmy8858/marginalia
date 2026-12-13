"use client";

import { useSyncExternalStore } from "react";

/** A media query's current answer. The server (and the first client render) use `fallback`. */
export function useMediaQuery(query: string, fallback = false): boolean {
  return useSyncExternalStore(
    (onChange) => {
      const list = window.matchMedia(query);
      list.addEventListener("change", onChange);
      return () => list.removeEventListener("change", onChange);
    },
    () => window.matchMedia(query).matches,
    () => fallback,
  );
}

export function useReducedMotion(): boolean {
  return useMediaQuery("(prefers-reduced-motion: reduce)", false);
}

/** The width at which the margin column appears (docs/DESIGN.md). */
export const WIDE = "(min-width: 1024px)";
