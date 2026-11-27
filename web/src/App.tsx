import { ThemeToggle } from '@/components/theme-toggle'

export default function App() {
  return (
    <div className="flex min-h-svh flex-col">
      <header className="border-b">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between px-4">
          <span className="text-sm font-semibold tracking-tight">ChartLint</span>
          <ThemeToggle />
        </div>
      </header>

      <main className="mx-auto flex w-full max-w-6xl flex-1 flex-col justify-center px-4 py-16">
        <h1 className="max-w-2xl text-4xl font-semibold tracking-tight text-balance">
          Find out how a chart misleads, and see the honest version.
        </h1>
        <p className="mt-4 max-w-xl text-pretty text-muted-foreground">
          Paste a Vega-Lite spec or matplotlib code. ChartLint flags truncated axes, distorted
          aspect ratios, mismatched dual axes, and more, then shows each fix side by side.
        </p>
      </main>
    </div>
  )
}
