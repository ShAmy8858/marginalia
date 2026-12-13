import type { Metadata } from "next";
import Link from "next/link";

import { UploadPanel } from "@/features/upload/components/upload-panel";

export const metadata: Metadata = {
  title: "Ask about your PDF",
  description: "Upload a PDF and ask about it with the same cited answers. The file is deleted after an hour.",
  alternates: { canonical: "/file" },
};

export default function FilePage() {
  return (
    <main id="main" className="mx-auto max-w-6xl px-4 pt-12 sm:px-6 sm:pt-16">
      <header className="measure">
        <h1 className="font-serif text-display text-ink">Ask about your own PDF</h1>
        <p className="mt-5 font-serif text-reading text-graphite">
          The same reader, with your file in place of the handbook. Only this browser tab can ask about it, and the
          file and everything read from it are deleted an hour after you upload it, or sooner if you ask. Questions
          about your file are not stored. <Link href="/privacy" className="text-oxblood underline">Privacy</Link>
        </p>
      </header>
      <div className="mt-10">
        <UploadPanel />
      </div>
    </main>
  );
}
