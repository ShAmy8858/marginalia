/** The mark from logos/marginalia.svg, drawn in the current text colour with an oxblood note. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" aria-hidden="true" focusable="false" className={className}>
      <rect x="10" y="6" width="44" height="52" rx="4" fill="none" stroke="currentColor" strokeWidth="4" />
      <line x1="38" y1="6" x2="38" y2="58" stroke="currentColor" strokeWidth="2" />
      <line x1="17" y1="20" x2="31" y2="20" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
      <line x1="17" y1="30" x2="31" y2="30" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
      <line x1="17" y1="40" x2="27" y2="40" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
      <circle cx="46" cy="30" r="4" className="fill-oxblood" />
    </svg>
  );
}
