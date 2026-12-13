"use client";

import { useEffect } from "react";

import { Button } from "@/components/ui/button";

export default function ErrorPage({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <main id="main" className="mx-auto max-w-6xl px-4 pt-12 sm:px-6 sm:pt-16">
      <div className="measure">
        <h1 className="font-serif text-title text-ink">This page did not load</h1>
        <p className="mt-4 font-serif text-reading text-graphite">
          Something failed while building it. Try again; if it keeps happening, come back in a few minutes.
        </p>
        {error.digest ? (
          <p className="mt-2 font-mono text-sm text-graphite">Reference {error.digest}</p>
        ) : null}
        <Button className="mt-8" onClick={reset}>
          Try again
        </Button>
      </div>
    </main>
  );
}
