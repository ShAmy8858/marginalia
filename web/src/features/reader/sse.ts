export type SseFrame = { event: string; data: string };

/**
 * An incremental parser for server-sent events read from a fetch body. EventSource cannot
 * POST, so /v1/ask is read with fetch and parsed here. Handles frames split across chunks,
 * CRLF line endings, comments and multi-line data.
 */
export class SseParser {
  private buffer = "";

  push(chunk: string): SseFrame[] {
    this.buffer += chunk;
    // A trailing "\r" may be the first half of "\r\n": keep it until the next chunk.
    const heldCr = this.buffer.endsWith("\r");
    const ready = (heldCr ? this.buffer.slice(0, -1) : this.buffer).replace(/\r\n?/g, "\n");
    const blocks = ready.split("\n\n");
    this.buffer = (blocks.pop() ?? "") + (heldCr ? "\r" : "");
    return blocks.flatMap((block) => parseBlock(block));
  }

  /** Whatever is left when the stream ends without a final blank line. */
  flush(): SseFrame[] {
    const rest = this.buffer.replace(/\r\n?/g, "\n").trim();
    this.buffer = "";
    return rest ? parseBlock(rest) : [];
  }
}

function parseBlock(block: string): SseFrame[] {
  let event = "message";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (line === "" || line.startsWith(":")) continue;
    const colon = line.indexOf(":");
    const name = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (name === "event") event = value;
    else if (name === "data") data.push(value);
  }
  return data.length ? [{ event, data: data.join("\n") }] : [];
}
