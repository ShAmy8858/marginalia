"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { LogoMark } from "@/components/ui/logo-mark";
import { site } from "@/config/site";
import { cn } from "@/lib/cn";

export function SiteHeader() {
  const pathname = usePathname();
  return (
    <header className="sticky top-0 z-30 border-b border-rule bg-paper/95 backdrop-blur-[2px]">
      <div className="mx-auto flex h-(--header-h) max-w-6xl items-center justify-between gap-4 px-4 sm:px-6">
        <Link href="/" className="flex items-center gap-2 rounded-sm text-ink no-underline">
          <LogoMark className="size-6 sm:size-7" />
          <span className="font-serif text-lg font-medium tracking-tight sm:text-xl">Marginalia</span>
        </Link>
        <nav aria-label="Main">
          <ul className="flex items-center sm:gap-2">
            {site.nav.map((item) => {
              const current = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    aria-current={current ? "page" : undefined}
                    className={cn(
                      "rounded-sm px-1.5 py-2 font-sans text-[0.8125rem] whitespace-nowrap no-underline sm:px-3 sm:text-sm",
                      "text-graphite transition-colors duration-(--dur-hover) hover:text-ink",
                      current && "text-ink underline decoration-oxblood decoration-2 underline-offset-[0.45rem]",
                    )}
                  >
                    {item.label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>
      </div>
    </header>
  );
}
