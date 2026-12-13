"use client";

import { useEffect, useRef, useState } from "react";

import { useReducedMotion } from "@/hooks/use-media-query";

import { advance } from "./reveal";

/**
 * How many words of an answer are visible. Accepted sentences are revealed at a reading pace;
 * under reduced motion, or for an answer that is not live, everything shows at once.
 */
export function useReveal(totalWords: number, live: boolean): number {
  const reduced = useReducedMotion();
  const animate = live && !reduced;
  const position = useRef(animate ? 0 : totalWords);
  const [shown, setShown] = useState(position.current);

  useEffect(() => {
    if (!animate) {
      position.current = totalWords;
      setShown(totalWords);
      return;
    }
    if (position.current >= totalWords) return;
    let frame = 0;
    let last = performance.now();
    const tick = (now: number) => {
      position.current = advance(position.current, totalWords, now - last);
      last = now;
      setShown(Math.floor(position.current));
      if (position.current < totalWords) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [animate, totalWords]);

  return animate ? shown : totalWords;
}
