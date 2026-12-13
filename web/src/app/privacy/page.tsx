import type { Metadata } from "next";

import { ProsePage } from "@/components/layout/prose-page";
import { publicEnv } from "@/config/env";

export const metadata: Metadata = {
  title: "Privacy",
  description: "What Marginalia keeps, for how long, and who else sees it.",
  alternates: { canonical: "/privacy" },
};

export default function PrivacyPage() {
  return (
    <ProsePage
      title="Privacy"
      lede="Marginalia is a demonstration. It keeps as little as it can, for as short a time as it can, and says so here."
    >
      <h2>Questions about the handbook</h2>
      <p>
        Each question is stored with the passages it matched, whether it was answered, and how long it took. That is
        how unanswered questions reach the owner’s desk, and how a request to talk to a person carries its context.
        Nothing ties a question to you unless you send it to a person. Questions are deleted after 90 days.
      </p>

      <h2>Your PDF</h2>
      <p>
        The text of an uploaded file and the passages made from it are deleted an hour after the upload, or at once
        when you choose “Delete my file now”. The file itself is not kept; only its text is read. Questions about
        your file are not stored. The key that lets your browser tab ask about the file is kept in that tab’s
        session storage and disappears when the tab closes; the server keeps only a hash of it.
      </p>

      <h2>Sending a question to a person</h2>
      <p>
        If you ask for a person, your email address, the name and note you give, and the question with its passages
        are emailed to the demo’s owner, who replies by email. The request is kept for 90 days, then deleted.
      </p>

      <h2>Limits and logs</h2>
      <p>
        To stop abuse, the server counts requests by a hash of your IP address. The counters expire within a day.
        Marginalia’s own logs record each request’s path, status and duration, never the question or your address.
        The hosting providers keep their own access logs under their own policies.
      </p>

      <h2>Who else handles the data</h2>
      <ul>
        <li>Groq writes the answers, and Google Gemini stands in when Groq is down: they receive the question and
          the passages, not who asked.</li>
        <li>Hugging Face hosts the server, Neon hosts the database, and Vercel serves these pages.</li>
        <li>Upstash holds the rate-limit counters, and Resend delivers handoff emails.</li>
      </ul>

      <h2>What is not here</h2>
      <p>
        No cookies, no analytics, no tracking pixels, no accounts. The fonts are served from this site.
      </p>

      <p>
        The code that does all of this is{" "}
        <a href={publicEnv.repoUrl} rel="noopener noreferrer" target="_blank">
          public
        </a>
        .
      </p>
    </ProsePage>
  );
}
