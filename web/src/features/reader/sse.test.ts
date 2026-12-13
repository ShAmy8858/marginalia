import { describe, expect, it } from "vitest";

import { SseParser } from "@/features/reader/sse";

describe("SseParser", () => {
  it("reads whole frames", () => {
    const parser = new SseParser();
    expect(parser.push('event: token\ndata: {"text":"Hi"}\n\n')).toEqual([
      { event: "token", data: '{"text":"Hi"}' },
    ]);
  });

  it("joins frames split across chunks at any point", () => {
    const stream = 'event: meta\ndata: {"a":1}\n\nevent: token\ndata: {"text":"x"}\n\n';
    for (let cut = 1; cut < stream.length; cut += 1) {
      const parser = new SseParser();
      const frames = [...parser.push(stream.slice(0, cut)), ...parser.push(stream.slice(cut))];
      expect(frames.map((frame) => frame.event)).toEqual(["meta", "token"]);
    }
  });

  it("handles CRLF, including a CR and LF in different chunks", () => {
    const parser = new SseParser();
    const frames = [...parser.push("event: done\r\ndata: {}\r"), ...parser.push("\n\r\n")];
    expect(frames).toEqual([{ event: "done", data: "{}" }]);
  });

  it("ignores comments and joins multi-line data", () => {
    const parser = new SseParser();
    expect(parser.push(": keep-alive\ndata: one\ndata: two\n\n")).toEqual([{ event: "message", data: "one\ntwo" }]);
  });

  it("flushes a last frame without a blank line", () => {
    const parser = new SseParser();
    expect(parser.push("event: done\ndata: {}")).toEqual([]);
    expect(parser.flush()).toEqual([{ event: "done", data: "{}" }]);
  });
});
