import Link from "next/link";

import { ProsePage } from "@/components/layout/prose-page";

export default function NotFound() {
  return (
    <ProsePage title="There is no page here">
      <p>The address may be mistyped, or the page has moved.</p>
      <p>
        <Link href="/">Ask the handbook a question</Link>
      </p>
    </ProsePage>
  );
}
