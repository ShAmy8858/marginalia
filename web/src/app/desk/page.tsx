import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";

import { cleanCursor, handoffs, unanswered, type Handoff, type Unanswered } from "@/features/desk/api";
import { dateTime, score, sectionOf } from "@/lib/format";

export const metadata: Metadata = {
  title: "Desk",
  robots: { index: false, follow: false },
};

type Props = { searchParams: Promise<Record<string, string | string[] | undefined>> };

const REASONS: Record<string, string> = {
  low_confidence: "Nothing close enough",
  model_declined: "Model declined",
  no_supported_sentences: "No cited sentences",
  model_unavailable: "Model unavailable",
};

/** The owner's view: what people asked that the handbook did not answer, and who asked for a person. */
export default async function DeskPage({ searchParams }: Props) {
  const params = await searchParams;
  const u = cleanCursor(params.u);
  const h = cleanCursor(params.h);
  const [questions, people] = await Promise.all([unanswered(u), handoffs(h)]);

  const link = (next: { u?: string | null; h?: string | null }) => {
    const query = new URLSearchParams();
    const nu = next.u === undefined ? u : next.u;
    const nh = next.h === undefined ? h : next.h;
    if (nu) query.set("u", nu);
    if (nh) query.set("h", nh);
    const text = query.toString();
    return text ? `/desk?${text}` : "/desk";
  };

  return (
    <main id="main" className="mx-auto max-w-6xl px-4 pt-12 sm:px-6 sm:pt-16">
      <header className="measure">
        <h1 className="font-serif text-title text-ink">Desk</h1>
        <p className="mt-3 font-serif text-reading text-graphite">
          Questions about the handbook that got no answer, newest first, and the people who asked to hear from
          someone. Records older than the retention period are deleted by the hourly maintenance job.
        </p>
      </header>

      <Section
        id="unanswered"
        title="Unanswered questions"
        more={questions.ok && questions.page.nextCursor ? link({ u: questions.page.nextCursor }) : null}
        restart={u ? link({ u: null }) : null}
      >
        {!questions.ok ? (
          <Problem>{questions.message}</Problem>
        ) : questions.page.items.length === 0 ? (
          <Empty>No unanswered questions yet.</Empty>
        ) : (
          <QuestionsTable items={questions.page.items} />
        )}
      </Section>

      <Section
        id="handoffs"
        title="Sent to a person"
        more={people.ok && people.page.nextCursor ? link({ h: people.page.nextCursor }) : null}
        restart={h ? link({ h: null }) : null}
      >
        {!people.ok ? (
          <Problem>{people.message}</Problem>
        ) : people.page.items.length === 0 ? (
          <Empty>No one has asked for a person yet.</Empty>
        ) : (
          <HandoffsTable items={people.page.items} />
        )}
      </Section>
    </main>
  );
}

function Section({
  id,
  title,
  more,
  restart,
  children,
}: {
  id: string;
  title: string;
  more: string | null;
  restart: string | null;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby={id} className="mt-14">
      <h2 id={id} className="font-serif text-[1.5rem] text-ink">
        {title}
      </h2>
      <div className="mt-5">{children}</div>
      {more || restart ? (
        <nav aria-label={`${title} pages`} className="mt-4 flex gap-6 font-sans text-sm">
          {restart ? (
            <Link href={restart} className="text-oxblood underline">
              Back to the newest
            </Link>
          ) : null}
          {more ? (
            <Link href={more} className="text-oxblood underline">
              Older
            </Link>
          ) : null}
        </nav>
      ) : null}
    </section>
  );
}

function Problem({ children }: { children: ReactNode }) {
  return (
    <p className="border-l-2 border-oxblood pl-3 font-sans text-sm text-ink" role="alert">
      {children}
    </p>
  );
}

function Empty({ children }: { children: ReactNode }) {
  return <p className="font-sans text-sm text-graphite">{children}</p>;
}

function QuestionsTable({ items }: { items: Unanswered[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[48rem] border-collapse font-sans text-sm">
        <thead>
          <tr className="border-b border-line text-left text-graphite">
            <th scope="col" className="py-2 pr-4 font-medium">
              Asked
            </th>
            <th scope="col" className="py-2 pr-4 font-medium">
              Question
            </th>
            <th scope="col" className="py-2 pr-4 font-medium">
              Why
            </th>
            <th scope="col" className="py-2 pr-4 text-right font-medium">
              Score
            </th>
            <th scope="col" className="py-2 font-medium">
              Nearest pages
            </th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.id} className="border-b border-rule align-top">
              <td className="py-2.5 pr-4 whitespace-nowrap text-graphite tabular">{dateTime(item.createdAt)}</td>
              <th scope="row" className="max-w-sm py-2.5 pr-4 text-left font-normal text-ink">
                {item.question}
                {item.lookedFor !== item.question ? (
                  <span className="mt-1 block text-[0.8125rem] text-graphite">Searched as: {item.lookedFor}</span>
                ) : null}
              </th>
              <td className="py-2.5 pr-4 text-graphite">{item.reason ? (REASONS[item.reason] ?? item.reason) : "–"}</td>
              <td className="py-2.5 pr-4 text-right font-mono text-[0.8125rem] text-ink tabular">
                {score(item.topScore)}
              </td>
              <td className="py-2.5">
                <ul className="space-y-1">
                  {item.nearest.map((hit) => (
                    <li key={hit.passageId}>
                      {hit.url ? (
                        <a href={hit.url} className="text-ink underline" rel="noopener noreferrer" target="_blank">
                          {hit.title}
                        </a>
                      ) : (
                        hit.title
                      )}
                      {sectionOf(hit.headingPath) && sectionOf(hit.headingPath) !== hit.title ? (
                        <span className="text-graphite"> · {sectionOf(hit.headingPath)}</span>
                      ) : null}
                    </li>
                  ))}
                </ul>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const STATUS: Record<string, string> = {
  sent: "Sent",
  pending: "Waiting to retry",
  failed: "Gave up",
  not_configured: "Email not set up",
};

function HandoffsTable({ items }: { items: Handoff[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[44rem] border-collapse font-sans text-sm">
        <thead>
          <tr className="border-b border-line text-left text-graphite">
            <th scope="col" className="py-2 pr-4 font-medium">
              Asked
            </th>
            <th scope="col" className="py-2 pr-4 font-medium">
              From
            </th>
            <th scope="col" className="py-2 pr-4 font-medium">
              Note
            </th>
            <th scope="col" className="py-2 font-medium">
              Email
            </th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.id} className="border-b border-rule align-top">
              <td className="py-2.5 pr-4 whitespace-nowrap text-graphite tabular">{dateTime(item.createdAt)}</td>
              <th scope="row" className="py-2.5 pr-4 text-left font-normal text-ink">
                {item.name ? `${item.name} · ` : ""}
                <a href={`mailto:${item.email}`} className="underline">
                  {item.email}
                </a>
              </th>
              <td className="max-w-sm py-2.5 pr-4 text-ink">{item.note || <span className="text-graphite">–</span>}</td>
              <td className="py-2.5 text-graphite">
                {STATUS[item.status] ?? item.status}
                {item.attempts > 1 ? `, ${item.attempts} tries` : ""}
                {item.sentAt ? <span className="block text-[0.8125rem]">{dateTime(item.sentAt)}</span> : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
