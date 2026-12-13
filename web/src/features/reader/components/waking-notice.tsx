"use client";

import type { Awake } from "../use-awake";

/** Shown only when the API is slow to answer: the free host puts it to sleep when idle. */
export function WakingNotice({ awake }: { awake: Awake }) {
  if (awake.state === "waking") {
    return (
      <p role="status" className="border-l-2 border-oxblood pl-3 font-sans text-sm text-graphite">
        The server is waking up after a quiet spell; on the free host this takes up to a minute.{" "}
        <span className="tabular">{awake.seconds} s</span>
      </p>
    );
  }
  if (awake.state === "down") {
    return (
      <p role="alert" className="border-l-2 border-oxblood pl-3 font-sans text-sm text-ink">
        The server has not answered for three minutes. It may be restarting; try again later.
      </p>
    );
  }
  return null;
}
