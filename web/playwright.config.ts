import { defineConfig } from '@playwright/test';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const baseURL = 'http://127.0.0.1:18794';
export default defineConfig({
  testDir: './e2e',
  // 所有页面共用同一个 ALDS 实例，切换示例会替换整个工作区。
  workers: 1,
  use: { baseURL, launchOptions: { args: ['--enable-unsafe-swiftshader'] } },
  webServer: {
    command:
      'npm run build && uv run --project .. uvicorn alds.bootstrap.application:create_app --factory --port 18794',
    env: { ALDS_DATA_DIR: mkdtempSync(join(tmpdir(), 'alds-e2e-')) },
    url: baseURL + '/api/v1/health',
    reuseExistingServer: false,
  },
});
