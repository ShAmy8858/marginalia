import type { ReactNode } from "react";

import { cn } from "@/lib/cn";

/**
 * How to read an answer, shown before the first question. The specimen is a real answer
 * from the handbook's Leave Types page; the notes sit level with the lines they explain.
 */
export function ReadingGuide() {
  return (
    <section aria-labelledby="reading-guide" className="mt-16">
      <h2 id="reading-guide" className="font-sans text-sm font-medium text-graphite">
        How to read an answer
      </h2>
      <div className="mt-5">
        <Row
          note="Every sentence ends with the number of the passage it came from. A sentence the model wrote without a source is left out."
        >
          <p className="font-serif text-reading text-ink lg:text-reading-lg">
            GitLab provides 16 weeks of paid parental leave, which can be taken all at once or split into up to
            three segments.
            <Sup n={1} />
          </p>
        </Row>
        <Row
          note="Open a number to read the passage itself, with the words the sentence rests on highlighted and a link to the original page."
        >
          <figure className="border-l-2 border-rule pl-4">
            <figcaption className="font-sans text-[0.8125rem] text-graphite">
              Leave Types › GitLab Parental Leave
            </figcaption>
            <blockquote className="mt-2 font-serif text-reading text-ink">
              <mark className="highlight-stroke">GitLab provides 16 weeks of paid Parental Leave</mark>, which must
              be used prior to the child’s first birthday… You may take your Parental Leave all at once or{" "}
              <mark className="highlight-stroke">split it into up to three segments</mark>.
            </blockquote>
          </figure>
        </Row>
        <Row
          note="When the handbook does not answer a question, Marginalia says so, lists the nearest pages and offers to pass the question to a person."
          last
        >
          <p className="font-serif text-reading text-ink lg:text-reading-lg">
            The handbook does not say whether dogs can come to work on Fridays.
          </p>
        </Row>
      </div>
    </section>
  );
}

function Row({ children, note, last = false }: { children: ReactNode; note: string; last?: boolean }) {
  return (
    <div className="grid lg:grid-cols-[minmax(0,66ch)_var(--margin-w)] lg:gap-x-14">
      <div className={cn("pb-3", !last && "lg:pb-8")}>{children}</div>
      <p
        className={cn(
          "border-l-2 border-rule pl-3 font-sans text-sm leading-snug text-graphite",
          "lg:border-l lg:pl-6",
          last ? "lg:pb-0" : "pb-8",
        )}
      >
        {note}
      </p>
    </div>
  );
}

function Sup({ n }: { n: number }) {
  return <sup className="ml-0.5 font-mono text-[0.7em] font-medium text-oxblood">{n}</sup>;
}
