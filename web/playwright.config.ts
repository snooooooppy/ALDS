import { defineConfig } from '@playwright/test';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const port = 18894;
const baseURL = `http://127.0.0.1:${port}`;
export default defineConfig({
  testDir: './e2e',
  outputDir: './test-results',
  // The single test server shares one active order workspace across all browser contexts.
  workers: 1,
  use: { baseURL, launchOptions: { args: ['--enable-unsafe-swiftshader'] } },
  webServer: {
    command: `npm run build && cd .. && uv run uvicorn alds.bootstrap.application:create_app --factory --port ${port}`,
    env: { ALDS_DATA_DIR: mkdtempSync(join(tmpdir(), 'alds-e2e-')) },
    url: baseURL + '/api/v1/health',
    reuseExistingServer: false,
  },
});
