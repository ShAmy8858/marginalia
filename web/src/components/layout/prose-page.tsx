import type { ReactNode } from "react";

/** A plain reading page: one measured column. */
export function ProsePage({ title, lede, children }: { title: string; lede?: ReactNode; children: ReactNode }) {
  return (
    <main id="main" className="mx-auto max-w-6xl px-4 pt-12 sm:px-6 sm:pt-16">
      <div className="measure">
        <h1 className="font-serif text-title text-ink">{title}</h1>
        {lede ? <p className="mt-4 font-serif text-reading text-graphite">{lede}</p> : null}
        <div className="prose-body mt-10 space-y-5 font-serif text-reading text-ink [&_a]:text-oxblood [&_a]:underline [&_h2]:mt-10 [&_h2]:text-[1.375rem] [&_li]:ml-5 [&_li]:list-disc [&_ul]:space-y-2">
          {children}
        </div>
      </div>
    </main>
  );
}
