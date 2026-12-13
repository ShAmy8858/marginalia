import type { AnchorHTMLAttributes, ButtonHTMLAttributes } from "react";

import { cn } from "@/lib/cn";

type Variant = "primary" | "secondary" | "quiet";
type Size = "md" | "sm";

const BASE =
  "inline-flex shrink-0 items-center justify-center gap-2 rounded-sm font-sans font-medium whitespace-nowrap select-none";
const SIZES: Record<Size, string> = { md: "h-11 px-5 text-[0.9375rem]", sm: "h-9 px-3.5 text-sm" };

export function buttonClass(variant: Variant = "primary", size: Size = "md", className?: string): string {
  if (variant === "quiet") {
    return cn(
      "inline-flex items-center gap-1.5 font-sans text-sm text-oxblood underline decoration-1 underline-offset-4",
      "hover:decoration-2 disabled:cursor-not-allowed disabled:opacity-55",
      className,
    );
  }
  return cn("btn-fill", BASE, SIZES[size], className);
}

export type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: Size };

/** The skill's fill button: primary rests filled, secondary fills from its corners on hover. */
export function Button({ className, variant = "primary", size = "md", type = "button", ...props }: ButtonProps) {
  return (
    <button
      type={type}
      data-variant={variant}
      className={buttonClass(variant, size, className)}
      {...props}
    />
  );
}

export function ButtonLink({
  className,
  variant = "secondary",
  size = "md",
  ...props
}: AnchorHTMLAttributes<HTMLAnchorElement> & { variant?: Variant; size?: Size }) {
  return <a data-variant={variant} className={buttonClass(variant, size, className)} {...props} />;
}
