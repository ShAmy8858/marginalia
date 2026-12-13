export type Segment = { text: string; highlighted: boolean; order: number };

/** Cut a passage into plain and highlighted runs. Spans are clamped, sorted and merged. */
export function segments(text: string, spans: ReadonlyArray<readonly [number, number]>): Segment[] {
  const clean = spans
    .map(([start, end]) => [Math.max(0, Math.min(start, text.length)), Math.max(0, Math.min(end, text.length))] as const)
    .filter(([start, end]) => end > start)
    .sort((a, b) => a[0] - b[0]);
  const merged: [number, number][] = [];
  for (const [start, end] of clean) {
    const last = merged[merged.length - 1];
    if (last && start <= last[1]) last[1] = Math.max(last[1], end);
    else merged.push([start, end]);
  }
  const out: Segment[] = [];
  let cursor = 0;
  merged.forEach(([start, end], order) => {
    if (start > cursor) out.push({ text: text.slice(cursor, start), highlighted: false, order: -1 });
    out.push({ text: text.slice(start, end), highlighted: true, order });
    cursor = end;
  });
  if (cursor < text.length) out.push({ text: text.slice(cursor), highlighted: false, order: -1 });
  return out;
}
