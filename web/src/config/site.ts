import corpus from "@/content/corpus.json";

export const site = {
  name: "Marginalia",
  title: "Marginalia: answers from the handbook, cited in the margin",
  description:
    "Ask a question about the GitLab Handbook. Every sentence of the answer cites the passage it came from, and when the handbook has no answer, Marginalia says so.",
  nav: [
    { href: "/", label: "Handbook" },
    { href: "/file", label: "Your PDF" },
    { href: "/evaluation", label: "Evaluation" },
  ],
} as const;

export { corpus };

/** "b14f73c" from the full commit the corpus was ingested at. */
export function shortRef(ref: string | null | undefined): string {
  return ref ? ref.slice(0, 7) : "unknown";
}

const SECTION_NAMES: Record<string, string> = {
  "people-group": "People Group",
  "people-policies": "People Policies",
  "total-rewards": "Total Rewards",
  hiring: "Hiring",
  company: "Company",
  communication: "Communication",
  leadership: "Leadership",
  security: "Security",
  finance: "Finance",
};

/** "People Group, Hiring and Finance": the handbook sections in the corpus, by name. */
export function sectionNames(slugs: readonly string[]): string {
  const names = slugs.map(
    (slug) => SECTION_NAMES[slug] ?? slug.replace(/-/g, " ").replace(/^./, (c) => c.toUpperCase()),
  );
  if (names.length === 0) return "the handbook";
  if (names.length === 1) return `the ${names[0]} section`;
  return `the ${names.slice(0, -1).join(", ")} and ${names.at(-1)} sections`;
}
