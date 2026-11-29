import { type RefObject, useEffect, useRef, useState } from 'react'

/** Desktop widths, matching Tailwind's `lg` breakpoint where the article has two columns. */
export const STICKY_MEDIA = '(min-width: 1024px)'
/** Breathing room kept above and below a sticky block. */
export const STICKY_MARGIN = 48

/**
 * Whether the given blocks should stick while their column scrolls: only at desktop widths,
 * and only when every block fits in the viewport with room to spare. A block taller than
 * the screen would hide its own bottom if it stuck, so it scrolls normally instead.
 */
export function useStickyWhenFits(
  blocks: readonly RefObject<HTMLElement | null>[],
  /** Re-check when this changes, e.g. when a new result renders the blocks. */
  content?: unknown,
): boolean {
  const [sticky, setSticky] = useState(false)
  const last = useRef(false)

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return
    const media = window.matchMedia(STICKY_MEDIA)
    const check = (): void => {
      const elements = blocks.map((ref) => ref.current)
      const room = window.innerHeight - STICKY_MARGIN
      const next =
        media.matches &&
        elements.every((el) => el !== null && el.getBoundingClientRect().height <= room)
      // Only update on a change: resize events fire often, and an unchanged update would
      // still schedule a render.
      if (next !== last.current) {
        last.current = next
        setSticky(next)
      }
    }
    check()
    window.addEventListener('resize', check)
    media.addEventListener('change', check)
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(check)
    for (const ref of blocks) if (ref.current) observer?.observe(ref.current)
    return () => {
      window.removeEventListener('resize', check)
      media.removeEventListener('change', check)
      observer?.disconnect()
    }
  }, [blocks, content])

  return sticky
}
