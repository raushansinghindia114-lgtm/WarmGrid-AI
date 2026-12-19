import { defineConfig } from '@playwright/test'
if (!process.env.DYNAMODB_TABLE?.startsWith('warmgrid-e2e-') || !process.env.WARMGRID_PYTHON)
  throw new Error('Use npm run test:browser to provision test data.')
export default defineConfig({
  webServer: [
    {
      command:
        '"' +
        process.env.WARMGRID_PYTHON +
        '" -m uvicorn app.main:app --app-dir ../backend --host 127.0.0.1 --port 8016 --no-access-log',
      url: 'http://127.0.0.1:8016/health',
      reuseExistingServer: false,
    },
    {
      command:
        'node node_modules/vite/bin/vite.js build --mode e2e --outDir dist-e2e && node node_modules/vite/bin/vite.js preview --outDir dist-e2e --port 5186 --mode e2e --host 127.0.0.1 --strictPort',
      url: 'http://127.0.0.1:5186',
      reuseExistingServer: false,
    },
  ],
  testDir: './e2e',
  testMatch: '**/*.pw.mjs',
  outputDir: '../data/phase7/traces',
  timeout: 180000,
  expect: { timeout: 15000 },
  workers: 1,
  use: {
    baseURL: 'http://127.0.0.1:5186',
    channel: 'chrome',
    viewport: { width: 1440, height: 900 },
    actionTimeout: 15000,
  },
})
