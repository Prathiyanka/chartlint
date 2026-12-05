#!/usr/bin/env node
/**
 * Retakes the README screenshots in docs/images/ against a running local dev server.
 *
 *   node scripts/screenshots.mjs [--url http://127.0.0.1:5173]
 *
 * Needs the API and the web dev server running (see CLAUDE.md). Viewports are fixed so
 * the images don't depend on the size of anyone's browser window:
 *   desktop 1440x900 (light and dark), phone 390x844 at 2x pixel density.
 * Motion is reduced so highlights and the divider are captured at rest.
 */
import { mkdir, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { parseArgs } from 'node:util'

import { chromium } from 'playwright'

const { values } = parseArgs({
  options: {
    url: { type: 'string', default: process.env.CHARTLINT_WEB_URL ?? 'http://127.0.0.1:5173' },
  },
})
const BASE = values.url.replace(/\/$/, '')
const OUT = fileURLToPath(new URL('../docs/images/', import.meta.url))

const DESKTOP = { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 }
const PHONE = {
  viewport: { width: 390, height: 844 },
  deviceScaleFactor: 2,
  isMobile: true,
  hasTouch: true,
}
const JPEG = { type: 'jpeg', quality: 82 }

/** The example the README walks through: bars starting at 100, scored 92. */
const EXAMPLE_TITLE = 'Revenue grew 7%'

async function checkServer() {
  const failures = []
  for (const path of ['/', '/api/health']) {
    try {
      const response = await fetch(BASE + path)
      if (!response.ok) failures.push(`${path} returned ${String(response.status)}`)
    } catch (error) {
      failures.push(`${path}: ${error.cause?.code ?? error.message}`)
    }
  }
  if (failures.length) {
    console.error(`Can't reach the app at ${BASE} (${failures.join('; ')}).`)
    console.error(
      'Start the API and the web dev server first; see "README screenshots" in CLAUDE.md.',
    )
    process.exit(1)
  }
}

/** A fresh page with the theme set before the app reads it. */
async function openPage(browser, device, theme) {
  const context = await browser.newContext({
    ...device,
    colorScheme: theme,
    reducedMotion: 'reduce',
  })
  await context.addInitScript((value) => {
    localStorage.setItem('chartlint-theme', value)
  }, theme)
  const page = await context.newPage()
  await page.goto(BASE)
  await page.evaluate(() => document.fonts.ready)
  return page
}

/** Loads the README example from the gallery and waits until both charts are drawn. */
async function checkExample(page) {
  await page
    .getByRole('list', { name: 'Example gallery' })
    .getByRole('button', { name: EXAMPLE_TITLE })
    .click()
  const article = page.getByRole('article', { name: 'Fact check' })
  await article.waitFor()
  await waitForCharts(article)
  return article
}

async function waitForCharts(scope) {
  // Both the published and the corrected chart render as SVG once Vega has run.
  await scope.locator('[role="img"] svg').nth(1).waitFor()
  await scope.page().evaluate(() => document.fonts.ready)
}

async function selectNote(article, number) {
  await article
    .getByRole('list', { name: 'Issues' })
    .getByRole('listitem')
    .nth(number - 1)
    .getByRole('button')
    .first()
    .click()
  await article.getByTestId('highlight').first().waitFor()
}

/** Puts the top of the fact check at the top of the viewport. */
async function scrollTo(page, locator) {
  await locator.evaluate((element) => {
    element.scrollIntoView({ block: 'start' })
  })
  // Let sticky blocks re-measure after the scroll.
  await page.waitForTimeout(200)
}

const shots = [
  {
    file: 'gallery.jpg',
    device: DESKTOP,
    theme: 'light',
    async take(page) {
      const gallery = page.locator('section[aria-labelledby="gallery-heading"]')
      await gallery.scrollIntoViewIfNeeded()
      // The section has no padding of its own, so frame it with a margin of page.
      const box = await gallery.boundingBox()
      const margin = 32
      return page.screenshot({
        ...JPEG,
        fullPage: true,
        clip: {
          x: box.x - margin,
          y: box.y + (await page.evaluate(() => window.scrollY)) - margin,
          width: box.width + 2 * margin,
          height: box.height + 2 * margin,
        },
      })
    },
  },
  {
    file: 'slider-highlight.jpg',
    device: DESKTOP,
    theme: 'light',
    async take(page) {
      const article = await checkExample(page)
      await selectNote(article, 1)
      await scrollTo(page, article)
      return page.screenshot(JPEG)
    },
  },
  {
    file: 'what-if-dark.jpg',
    device: DESKTOP,
    theme: 'dark',
    async take(page) {
      const article = await checkExample(page)
      const start = article.getByLabel('Y-axis start value')
      await start.fill('60')
      await start.blur() // no focus ring or spinner in the picture
      await article.getByText(/Score \d+ \(was \d+\)/).waitFor()
      await waitForCharts(article)
      await scrollTo(page, article)
      return page.screenshot(JPEG)
    },
  },
  {
    file: 'phone.jpg',
    device: PHONE,
    theme: 'light',
    async take(page) {
      const article = await checkExample(page)
      await selectNote(article, 1)
      await scrollTo(page, article)
      return page.screenshot(JPEG)
    },
  },
]

await checkServer()
await mkdir(OUT, { recursive: true })
const browser = await chromium.launch()
try {
  for (const shot of shots) {
    const page = await openPage(browser, shot.device, shot.theme)
    const image = await shot.take(page)
    await writeFile(OUT + shot.file, image)
    const { width, height } = shot.device.viewport
    console.log(`docs/images/${shot.file}  ${String(width)}x${String(height)} ${shot.theme}`)
    await page.context().close()
  }
} finally {
  await browser.close()
}
