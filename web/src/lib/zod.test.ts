import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

const SRC = path.resolve(__dirname, "..");

function sourceFiles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return sourceFiles(full);
    return /\.tsx?$/.test(entry.name) && !entry.name.endsWith(".test.ts") ? [full] : [];
  });
}

describe("zod setup", () => {
  it("every file that uses zod imports the jitless setting first", () => {
    const offenders = sourceFiles(SRC)
      .filter((file) => !file.endsWith(path.join("lib", "zod.ts")))
      .filter((file) => {
        const text = readFileSync(file, "utf8");
        const valueImport = text.search(/^import \{[^}]*\} from "zod";$/m);
        if (valueImport === -1) return false;
        const setting = text.indexOf('import "@/lib/zod";');
        return setting === -1 || setting > valueImport;
      })
      .map((file) => path.relative(SRC, file));
    expect(offenders).toEqual([]);
  });
});
