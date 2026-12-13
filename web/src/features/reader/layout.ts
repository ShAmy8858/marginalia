export type NoteBox = { key: number; desired: number; height: number };

/**
 * Margin notes sit level with the sentence that first cites them. When two would overlap the
 * later one moves down, the way a printer sets crowded marginalia.
 */
export function placeNotes(boxes: NoteBox[], gap = 12): Map<number, number> {
  const placed = new Map<number, number>();
  let floor = -Infinity;
  for (const box of [...boxes].sort((a, b) => a.desired - b.desired || a.key - b.key)) {
    const top = Math.max(box.desired, floor);
    placed.set(box.key, top);
    floor = top + box.height + gap;
  }
  return placed;
}

/** The total height the margin needs, so the column grows instead of notes spilling out. */
export function marginHeight(boxes: NoteBox[], placed: Map<number, number>): number {
  return boxes.reduce((max, box) => Math.max(max, (placed.get(box.key) ?? 0) + box.height), 0);
}
