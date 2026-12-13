"use client";

import { useCallback, useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

import { cn } from "@/lib/cn";
import { score } from "@/lib/format";

import { wrongSide, type EvalQuestion } from "../data";

type Props = { questions: EvalQuestion[]; threshold: number };

type Dot = { q: EvalQuestion; x: number; y: number; row: number; wrong: boolean };

const DOMAIN: [number, number] = [0.5, 0.95];
const R = 4; // >= 8 px markers
const RING = 2; // surface ring
const STEP = R * 2 + RING + 1; // lane spacing, so rings never overlap
const PAD_X = 20; // room for the first and last tick labels
const ROW_LABEL = 26;
const ROW_GAP = 22;
const AXIS = 44;
const TOP = 26; // room for the gate's label

const ROWS = [
  { expect: "answer" as const, label: "The handbook answers these" },
  { expect: "refuse" as const, label: "The handbook does not answer these" },
];

/** Centred beeswarm: each dot takes the nearest free lane (0, -1, +1, -2, …) at its x. */
function swarm(xs: number[]): number[] {
  const lanes: number[] = [];
  const placed: { x: number; lane: number }[] = [];
  for (const x of xs) {
    let lane = 0;
    for (let k = 0; k < 64; k += 1) {
      const candidate = k === 0 ? 0 : k % 2 === 1 ? -Math.ceil(k / 2) : Math.ceil(k / 2);
      if (!placed.some((p) => p.lane === candidate && Math.abs(p.x - x) < STEP)) {
        lane = candidate;
        break;
      }
    }
    placed.push({ x, lane });
    lanes.push(lane);
  }
  return lanes;
}

/**
 * Where each eval question's closest passage scores, by what it should get. The dashed line is
 * the confidence gate: to its left, Marginalia refuses without asking the model.
 */
export function ScoreStrip({ questions, threshold }: Props) {
  const wrap = useRef<HTMLDivElement>(null);
  // Measured before the first draw, so a phone never gets a desktop-width chart.
  const [measured, setMeasured] = useState<number | null>(null);
  const width = measured ?? 720;
  const [active, setActive] = useState<number | null>(null);
  const descId = useId();

  useEffect(() => {
    const element = wrap.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setMeasured(Math.max(280, Math.round(entry.contentRect.width)));
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const scale = useCallback(
    (value: number) => PAD_X + ((value - DOMAIN[0]) / (DOMAIN[1] - DOMAIN[0])) * (width - PAD_X * 2),
    [width],
  );
  const ticks = useMemo(() => {
    const step = width < 560 ? 0.1 : 0.05;
    const out: number[] = [];
    for (let t = DOMAIN[0]; t <= DOMAIN[1] + 1e-9; t += step) out.push(Math.round(t * 100) / 100);
    return out;
  }, [width]);

  const { dots, rows, height } = useMemo(() => {
    const placedDots: Dot[] = [];
    type RowBox = { label: string; top: number; centre: number; count: number; bandTop: number; bandBottom: number };
    const rowBoxes: RowBox[] = [];
    let cursor = TOP;
    ROWS.forEach((row, rowIndex) => {
      const members = questions
        .filter((q) => q.expect === row.expect && q.bestSimilarity !== null)
        .sort((a, b) => a.bestSimilarity! - b.bestSimilarity!);
      const xs = members.map((q) => scale(Math.min(DOMAIN[1], Math.max(DOMAIN[0], q.bestSimilarity!))));
      const lanes = swarm(xs);
      const spread = Math.max(0, ...lanes.map(Math.abs));
      const top = cursor;
      const centre = top + ROW_LABEL + spread * STEP + R + RING;
      members.forEach((q, i) => {
        placedDots.push({ q, x: xs[i]!, y: centre + lanes[i]! * STEP, row: rowIndex, wrong: wrongSide(q) });
      });
      const bottom = centre + spread * STEP + R + RING;
      // The band the dots sit in; rules stop above it so they never cross the row's label.
      rowBoxes.push({
        label: row.label,
        top,
        centre,
        count: members.length,
        bandTop: top + ROW_LABEL - 8,
        bandBottom: bottom + 6,
      });
      cursor = bottom + ROW_GAP;
    });
    return { dots: placedDots, rows: rowBoxes, height: cursor - ROW_GAP + AXIS };
  }, [questions, scale]);

  const plotBottom = height - AXIS;
  // Vertical rules run through each row's dots and down to the axis, skipping the labels.
  const bands = rows.map(
    (row, index) => [row.bandTop, index === rows.length - 1 ? plotBottom : row.bandBottom] as const,
  );
  const gateX = scale(threshold);
  const current = active === null ? null : dots[active];

  function nearest(event: PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const px = event.clientX - box.left;
    const py = event.clientY - box.top;
    let best: number | null = null;
    let bestDistance = 16; // a 32 px hit area around each 8 px dot
    dots.forEach((dot, index) => {
      const distance = Math.hypot(dot.x - px, dot.y - py);
      if (distance < bestDistance) {
        best = index;
        bestDistance = distance;
      }
    });
    setActive(best);
  }

  function onKey(event: KeyboardEvent<HTMLDivElement>) {
    if (!dots.length) return;
    const index = active ?? -1;
    let next = index;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") next = Math.min(dots.length - 1, index + 1);
    else if (event.key === "ArrowLeft" || event.key === "ArrowUp") next = Math.max(0, index <= 0 ? 0 : index - 1);
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = dots.length - 1;
    else if (event.key === "Escape") {
      setActive(null);
      return;
    } else return;
    event.preventDefault();
    setActive(next);
  }

  const readout = current ? describe(current.q, threshold) : "";

  return (
    <div>
      <div
        ref={wrap}
        tabIndex={0}
        role="group"
        aria-roledescription="chart"
        aria-label="Score of the closest passage for each of the 50 questions. Arrow keys step through the questions."
        aria-describedby={descId}
        onKeyDown={onKey}
        onBlur={() => setActive(null)}
        className={cn("relative rounded-sm", measured === null && "min-h-56")}
      >
        {measured === null ? null : (
        <svg
          width={width}
          height={height}
          className="block overflow-visible"
          onPointerMove={nearest}
          onPointerLeave={() => setActive(null)}
          aria-hidden="true"
        >
          {bands.map(([from, to]) =>
            ticks.map((t) => (
              <line
                key={`${t}-${from}`}
                x1={scale(t)}
                x2={scale(t)}
                y1={from}
                y2={to}
                className="stroke-rule"
                strokeWidth={1}
                shapeRendering="crispEdges"
              />
            )),
          )}

          {[[TOP - 6, TOP] as const, ...bands].map(([from, to]) => (
            <line
              key={`gate-${from}`}
              x1={gateX}
              x2={gateX}
              y1={from}
              y2={to}
              className="stroke-graphite"
              strokeWidth={1.5}
              strokeDasharray="6 4"
            />
          ))}
          <text
            x={gateX + 6}
            y={TOP - 10}
            className="fill-ink font-sans text-[13px] font-medium"
            textAnchor={gateX > width - 140 ? "end" : "start"}
          >
            Gate {threshold.toFixed(2)}
          </text>

          {dots.map((dot, index) => (
            <circle
              key={dot.q.id}
              cx={dot.x}
              cy={dot.y}
              r={index === active ? R + 1.5 : R}
              strokeWidth={RING}
              className={cn("stroke-paper", dot.wrong ? "fill-oxblood" : "fill-line")}
            />
          ))}

          {/* Row labels last, so the gate line and the dots pass under them. */}
          {rows.map((row) => (
            <text key={row.label} x={0} y={row.top + 12} className="fill-graphite font-sans text-[13px]">
              {row.label} · {row.count}
            </text>
          ))}
          <line x1={PAD_X} x2={width - PAD_X} y1={plotBottom} y2={plotBottom} className="stroke-line" strokeWidth={1} />
          {ticks.map((t) => (
            <text
              key={t}
              x={scale(t)}
              y={plotBottom + 18}
              textAnchor="middle"
              className="fill-graphite font-mono text-[12px] tabular"
            >
              {t.toFixed(2)}
            </text>
          ))}
          <text x={width / 2} y={plotBottom + 38} textAnchor="middle" className="fill-graphite font-sans text-[12px]">
            Similarity of the closest passage (cosine, 0 to 1)
          </text>
        </svg>
        )}

        {current ? (
          <div
            className="pointer-events-none absolute z-10 w-64 rounded-sm border border-rule bg-paper px-3 py-2 font-sans text-[0.8125rem] shadow-sheet"
            style={{
              left: Math.min(Math.max(0, current.x - 128), width - 256),
              top: current.row === 0 ? current.y + 14 : current.y - 14,
              transform: current.row === 0 ? undefined : "translateY(-100%)",
            }}
          >
            <p className="font-mono text-sm font-medium text-ink tabular">{score(current.q.bestSimilarity)}</p>
            <p className="mt-1 leading-snug text-ink">{current.q.question}</p>
            <p className="mt-1 text-graphite">{verdict(current.q, threshold)}</p>
          </div>
        ) : null}
      </div>

      <p className="sr-only" aria-live="polite">
        {readout}
      </p>

      <ul id={descId} className="mt-4 flex flex-wrap gap-x-6 gap-y-2 font-sans text-[0.8125rem] text-graphite">
        <li className="flex items-center gap-2">
          <svg width="12" height="12" aria-hidden="true">
            <circle cx="6" cy="6" r="4" className="fill-line" />
          </svg>
          On the expected side of the gate
        </li>
        <li className="flex items-center gap-2">
          <svg width="12" height="12" aria-hidden="true">
            <circle cx="6" cy="6" r="4" className="fill-oxblood" />
          </svg>
          On the wrong side: left for the model to decline
        </li>
        <li className="flex items-center gap-2">
          <svg width="18" height="12" aria-hidden="true">
            <line x1="1" x2="17" y1="6" y2="6" className="stroke-graphite" strokeWidth="1.5" strokeDasharray="6 4" />
          </svg>
          Gate: below it, Marginalia refuses without asking the model
        </li>
      </ul>
    </div>
  );
}

function verdict(q: EvalQuestion, threshold: number): string {
  const side = (q.bestSimilarity ?? 0) >= threshold ? "above the gate" : "below the gate";
  if (q.expect === "answer") return `Should be answered; ${side}.`;
  return q.passedGate ? `Should be refused; ${side}, so the model must decline it.` : `Should be refused; ${side}.`;
}

function describe(q: EvalQuestion, threshold: number): string {
  return `${q.question} Score ${score(q.bestSimilarity)}. ${verdict(q, threshold)}`;
}
