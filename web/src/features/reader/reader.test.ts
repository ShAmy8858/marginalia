import { describe, expect, it } from "vitest";

import { segments } from "./highlight";
import { marginHeight, placeNotes } from "./layout";
import { answerText, applyEvent, firstCitations, newTurn, paragraphs, type Turn } from "./reducer";
import { advance, perSentence, visibleWords, wordCount, WORDS_PER_SECOND } from "./reveal";
import { parseEvent, type AskEvent } from "./schema";

const note = (n: number) => ({
  n,
  passageId: `00000000-0000-4000-8000-00000000000${n}`,
  title: "Leave Types",
  headingPath: ["Leave Types", "GitLab Parental Leave"],
  url: "https://handbook.gitlab.com/handbook/people-group/time-off-and-absence/leave-types/#gitlab-parental-leave",
  page: null,
});

const sentence = (index: number, cites: number[], paragraph = 0) => ({
  index,
  paragraph,
  text: `Sentence ${index}.`,
  citations: cites.map((n) => ({ n, spans: [[0, 4]] as [number, number][] })),
});

function run(events: AskEvent[]): Turn {
  return events.reduce(applyEvent, newTurn("t1", "How long is parental leave?", "corpus"));
}

describe("parseEvent", () => {
  it("accepts the API's events", () => {
    expect(parseEvent("note", JSON.stringify(note(1)))?.type).toBe("note");
    expect(parseEvent("done", '{"outcome":"answered","model":"m","latencyMs":10}')?.type).toBe("done");
  });

  it("drops unknown and malformed frames instead of trusting them", () => {
    expect(parseEvent("token", '{"text":"x"}')).toBeNull();
    expect(parseEvent("sentence", "not json")).toBeNull();
    expect(parseEvent("sentence", JSON.stringify({ ...sentence(0, []), citations: [] }))).toBeNull();
    expect(parseEvent("note", JSON.stringify({ ...note(1), n: 0 }))).toBeNull();
    expect(parseEvent("__proto__", "{}")).toBeNull();
  });
});

describe("reducer", () => {
  it("builds an answer from notes and sentences", () => {
    const turn = run([
      { type: "meta", data: { questionId: "q", lookedFor: "parental leave length", scope: "corpus", bestSimilarity: 0.9 } },
      { type: "note", data: note(1) },
      { type: "sentence", data: sentence(0, [1]) },
      { type: "note", data: note(2) },
      { type: "sentence", data: sentence(1, [2, 1], 1) },
      { type: "dropped", data: { count: 2 } },
      { type: "done", data: { outcome: "answered", model: "m", latencyMs: 1200 } },
    ]);
    expect(turn.status).toBe("done");
    expect(turn.questionId).toBe("q");
    expect(turn.notes.map((n) => n.n)).toEqual([1, 2]);
    expect(turn.sentences).toHaveLength(2);
    expect(turn.dropped).toBe(2);
    expect(paragraphs(turn.sentences).map((p) => p.length)).toEqual([1, 1]);
    expect([...firstCitations(turn.sentences)]).toEqual([
      [1, 0],
      [2, 1],
    ]);
    expect(answerText(turn)).toBe("Sentence 0. Sentence 1.");
  });

  it("refuses to show a sentence whose note has not arrived", () => {
    const turn = run([{ type: "sentence", data: sentence(0, [1]) }]);
    expect(turn.sentences).toEqual([]);
  });

  it("ignores a repeated note", () => {
    const turn = run([
      { type: "note", data: note(1) },
      { type: "note", data: note(1) },
    ]);
    expect(turn.notes).toHaveLength(1);
  });
});

describe("reveal", () => {
  it("counts and shows words with their own spacing", () => {
    expect(wordCount("  Sixteen weeks  of leave. ")).toBe(4);
    expect(wordCount("")).toBe(0);
    expect(visibleWords("Sixteen weeks  of leave.", 2)).toBe("Sixteen weeks");
    expect(visibleWords("One two", 9)).toBe("One two");
    expect(visibleWords("One two", 0)).toBe("");
  });

  it("reads at a steady pace and catches up when the queue is long", () => {
    expect(advance(0, 100, 1000)).toBeGreaterThan(WORDS_PER_SECOND);
    expect(advance(0, 10, 1000)).toBe(10);
    expect(advance(0, 32, 1000)).toBe(WORDS_PER_SECOND);
    // 600 words behind: never more than about three seconds of lag.
    expect(advance(0, 600, 1000)).toBe(200);
    expect(advance(5, 5, 1000)).toBe(5);
  });

  it("splits revealed words across sentences in order", () => {
    expect(perSentence(["one two three", "four five"], 4.6)).toEqual([3, 1]);
    expect(perSentence(["one two", "three"], 0)).toEqual([0, 0]);
  });
});

describe("highlight segments", () => {
  it("cuts the passage into plain and highlighted runs", () => {
    expect(segments("abcdefghij", [[2, 4], [6, 8]])).toEqual([
      { text: "ab", highlighted: false, order: -1 },
      { text: "cd", highlighted: true, order: 0 },
      { text: "ef", highlighted: false, order: -1 },
      { text: "gh", highlighted: true, order: 1 },
      { text: "ij", highlighted: false, order: -1 },
    ]);
  });

  it("merges overlaps and ignores spans outside the text", () => {
    expect(segments("abcdef", [[3, 5], [1, 4], [9, 12], [4, 4]]).map((s) => [s.text, s.highlighted])).toEqual([
      ["a", false],
      ["bcde", true],
      ["f", false],
    ]);
    expect(segments("abc", [])).toEqual([{ text: "abc", highlighted: false, order: -1 }]);
  });
});

describe("margin layout", () => {
  it("keeps notes level with their sentences and pushes crowded ones down", () => {
    const boxes = [
      { key: 1, desired: 0, height: 40 },
      { key: 2, desired: 20, height: 40 },
      { key: 3, desired: 200, height: 40 },
    ];
    const placed = placeNotes(boxes, 10);
    expect(placed.get(1)).toBe(0);
    expect(placed.get(2)).toBe(50);
    expect(placed.get(3)).toBe(200);
    expect(marginHeight(boxes, placed)).toBe(240);
  });
});
