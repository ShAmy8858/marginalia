/** Word-by-word reveal of accepted sentences, at a reading pace that never falls far behind. */

export const WORDS_PER_SECOND = 16;
/** When the queue grows, speed up so the text is never more than this far behind the server. */
export const MAX_LAG_SECONDS = 3;

export function wordCount(text: string): number {
  const words = text.trim().split(/\s+/);
  return words[0] === "" ? 0 : words.length;
}

/** How many words are revealed after `elapsedMs`, from `revealed` (fractional) of `total`. */
export function advance(revealed: number, total: number, elapsedMs: number): number {
  const backlog = total - revealed;
  if (backlog <= 0) return total;
  const rate = Math.max(WORDS_PER_SECOND, backlog / MAX_LAG_SECONDS);
  return Math.min(total, revealed + (rate * Math.max(0, elapsedMs)) / 1000);
}

/** The first `words` words of `text`, keeping its own spacing. */
export function visibleWords(text: string, words: number): string {
  if (words <= 0) return "";
  const pattern = /\S+/g;
  let seen = 0;
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(text)) !== null) {
    seen += 1;
    if (seen === words) return text.slice(0, match.index + match[0].length);
  }
  return text;
}

/** Split a revealed word count across sentences: how many words of each are visible. */
export function perSentence(texts: string[], revealed: number): number[] {
  let left = Math.floor(revealed);
  return texts.map((text) => {
    const count = wordCount(text);
    const shown = Math.max(0, Math.min(count, left));
    left -= shown;
    return shown;
  });
}
