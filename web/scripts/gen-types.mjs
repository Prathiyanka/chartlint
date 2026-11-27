// Generate TypeScript types from the committed JSON Schemas in ../schemas.
// The schemas are exported from the Python models, so these types can't drift from the
// API. CI regenerates them and fails if the committed output differs.
import { mkdir, readdir, readFile, writeFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

import { compile } from 'json-schema-to-typescript'

const here = dirname(fileURLToPath(import.meta.url))
const schemaDir = join(here, '..', '..', 'schemas')
const outDir = join(here, '..', 'src', 'generated')

// Only the HTTP contract. Its schemas embed the domain types (report, issue, spec).
const files = (await readdir(schemaDir)).filter((f) =>
  /^(analyze-|error-|rule-).*\.schema\.json$/.test(f),
)

// Pydantic titles every property ("Title", "Strength", ...). json2ts would turn each one into
// a named alias (Title1, Title2, ...), so drop property-level titles and keep the model titles.
function stripPropertyTitles(node) {
  if (Array.isArray(node)) return node.forEach(stripPropertyTitles)
  if (node === null || typeof node !== 'object') return
  if (node.properties) for (const prop of Object.values(node.properties)) delete prop.title
  Object.values(node).forEach(stripPropertyTitles)
}

await mkdir(outDir, { recursive: true })
for (const file of files.sort()) {
  const schema = JSON.parse(await readFile(join(schemaDir, file), 'utf8'))
  stripPropertyTitles(schema)
  const ts = await compile(schema, schema.title, {
    additionalProperties: false,
    unknownAny: true,
    bannerComment: `/* Generated from schemas/${file} by scripts/gen-types.mjs. Do not edit. */`,
    style: { semi: false, singleQuote: true, printWidth: 100 },
  })
  const out = join(outDir, file.replace('.schema.json', '.ts'))
  await writeFile(out, ts)
  console.log(`wrote ${out}`)
}
