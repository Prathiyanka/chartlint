import '@testing-library/jest-dom/vitest'

import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

// Testing Library only auto-cleans when test globals are enabled; we use explicit imports.
afterEach(() => {
  cleanup()
})

// jsdom doesn't implement scrolling.
Element.prototype.scrollIntoView = () => undefined
