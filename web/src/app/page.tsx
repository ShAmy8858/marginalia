import { corpus, sectionNames, shortRef } from "@/config/site";
import { longDate } from "@/lib/format";
import { Reader } from "@/features/reader/components/reader";
import { ReadingGuide } from "@/features/reader/components/reading-guide";

const STARTERS = [
  "How many weeks of paid parental leave does GitLab provide?",
  "How long can a digital nomad work from another country without a relocation request?",
  "What is the most a team meal can cost per person on the Navan card?",
  "Can I bring my dog to work on Fridays?",
] as const;

export default function HandbookPage() {
  return (
    <main id="main" className="mx-auto max-w-6xl px-4 pt-12 sm:px-6 sm:pt-16">
      <header className="measure">
        <h1 className="font-serif text-display text-ink">
          Answers from the GitLab Handbook, with every sentence cited in the margin
        </h1>
        <p className="mt-5 font-sans text-sm text-graphite">
          {corpus.documents} pages from {sectionNames(corpus.sections)}, at commit{" "}
          <span className="font-mono text-[0.8125rem]">{shortRef(corpus.ref)}</span>, read on {longDate(corpus.ingestedAt)}.
        </p>
      </header>
      <div className="mt-10">
        <Reader
          scope="corpus"
          label="Ask the handbook"
          placeholder="For example: when should I tell my manager about parental leave?"
          starters={STARTERS}
          afterForm={<ReadingGuide />}
        />
      </div>
    </main>
  );
}
