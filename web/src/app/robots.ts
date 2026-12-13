import type { MetadataRoute } from "next";

import { publicEnv } from "@/config/env";

export default function robots(): MetadataRoute.Robots {
  if (process.env.VERCEL_ENV !== "production") {
    return { rules: { userAgent: "*", disallow: "/" } };
  }
  return {
    rules: { userAgent: "*", allow: "/", disallow: "/desk" },
    sitemap: `${publicEnv.siteUrl}/sitemap.xml`,
  };
}
