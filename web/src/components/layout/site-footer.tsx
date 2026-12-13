import Link from "next/link";

import { corpus, shortRef } from "@/config/site";
import { publicEnv } from "@/config/env";
import { longDate } from "@/lib/format";

export function SiteFooter() {
  return (
    <footer className="mt-24 border-t border-rule">
      <div className="mx-auto grid max-w-6xl gap-6 px-4 py-10 font-sans text-sm text-graphite sm:px-6 md:grid-cols-[1fr_auto]">
        <p className="max-w-2xl">
          Answers come from {corpus.documents} pages of the{" "}
          <a href={corpus.url} className="text-ink underline" rel="noopener noreferrer" target="_blank">
            {corpus.name}
          </a>{" "}
          ({corpus.sections.length} sections, commit{" "}
          <span className="font-mono text-[0.8125rem]">{shortRef(corpus.ref)}</span>, read on {longDate(corpus.ingestedAt)}
          ), {corpus.attribution}, under{" "}
          <a href={corpus.licenceUrl} className="text-ink underline" rel="noopener noreferrer" target="_blank">
            {corpus.licence}
          </a>
          . Marginalia is a demonstration and is not affiliated with GitLab. Check anything important against the
          original page.
        </p>
        <ul className="flex gap-5 md:justify-end">
          <li>
            <Link href="/privacy" className="text-ink underline">
              Privacy
            </Link>
          </li>
          <li>
            <a href={publicEnv.repoUrl} className="text-ink underline" rel="noopener noreferrer" target="_blank">
              Source code
            </a>
          </li>
        </ul>
      </div>
    </footer>
  );
}
