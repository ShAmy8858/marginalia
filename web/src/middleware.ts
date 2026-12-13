import { NextResponse, type NextRequest } from "next/server";

import { checkBasicAuth } from "@/lib/basic-auth";
import { buildCsp } from "@/lib/csp";

const DESK_REALM = 'Basic realm="Marginalia desk", charset="UTF-8"';

export function middleware(request: NextRequest) {
  const path = request.nextUrl.pathname;
  if (path === "/desk" || path.startsWith("/desk/")) {
    const result = checkBasicAuth(request.headers.get("authorization"), process.env.DESK_USER, process.env.DESK_PASSWORD);
    if (result === "disabled") {
      return new NextResponse("Not found", { status: 404, headers: { "Cache-Control": "no-store" } });
    }
    if (result === "denied") {
      return new NextResponse("Sign in to open the desk.", {
        status: 401,
        headers: { "WWW-Authenticate": DESK_REALM, "Cache-Control": "no-store" },
      });
    }
  }

  const nonce = btoa(crypto.randomUUID());
  const csp = buildCsp({
    nonce,
    apiUrl: process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000",
    dev: process.env.NODE_ENV === "development",
    https: (process.env.NEXT_PUBLIC_SITE_URL ?? "").startsWith("https://"),
  });
  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("x-nonce", nonce);
  requestHeaders.set("Content-Security-Policy", csp);

  const response = NextResponse.next({ request: { headers: requestHeaders } });
  response.headers.set("Content-Security-Policy", csp);
  return response;
}

export const config = {
  // Every page, including prefetches (a desk prefetch must not skip the password).
  matcher: [
    "/((?!_next/static|_next/image|favicon.ico|icon.svg|apple-icon.png|icon-192.png|icon-512.png|opengraph-image|twitter-image|robots.txt|sitemap.xml|manifest.webmanifest).*)",
  ],
};
