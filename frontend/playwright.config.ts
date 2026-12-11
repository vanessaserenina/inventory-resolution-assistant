import { defineConfig } from '@playwright/test'
export default defineConfig({
  testDir: './tests', workers: 1,
  use: {trace: 'retain-on-failure', baseURL: process.env.DESK_URL || 'http://127.0.0.1:8000',
        channel: process.env.DESK_BROWSER || 'chromium'}
})
