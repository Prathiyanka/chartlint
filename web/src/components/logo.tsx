/** The ChartLint mark: three bars from a shared baseline, the last one corrected. */
export function Logo({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden className={className}>
      <rect width="32" height="32" rx="8" className="fill-foreground" />
      <rect x="7" y="16" width="4" height="9" rx="1" className="fill-background" />
      <rect x="14" y="11" width="4" height="14" rx="1" className="fill-background" />
      <rect x="21" y="6" width="4" height="19" rx="1" className="fill-highlight" />
    </svg>
  )
}
