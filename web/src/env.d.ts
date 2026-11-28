interface ImportMetaEnv {
  /** The API's public URL, baked in at build time (e.g. https://chartlint-api.onrender.com). */
  readonly VITE_API_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
