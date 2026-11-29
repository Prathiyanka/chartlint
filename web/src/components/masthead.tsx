import { ThemeToggle } from '@/components/theme-toggle'

/** The nameplate: serif wordmark over a thick-thin double rule, like a newspaper. */
export function Masthead() {
  return (
    <header className="rule-double bg-paper">
      <div className="mx-auto flex max-w-6xl items-end justify-between gap-4 px-4 pt-5 pb-2 sm:px-6">
        <a href="/" className="font-serif text-2xl font-bold tracking-tight text-ink no-underline">
          ChartLint
        </a>
        <nav aria-label="Site" className="flex items-center gap-4 text-sm text-ink-2">
          <a href="#how" className="underline-offset-4 hover:text-ink hover:underline">
            How it works
          </a>
          <a
            href="https://github.com/Prathiyanka/chartlint"
            target="_blank"
            rel="noreferrer"
            className="underline-offset-4 hover:text-ink hover:underline"
          >
            GitHub
          </a>
          <ThemeToggle />
        </nav>
      </div>
    </header>
  )
}
