import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  fullyParallel: false,
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:8010",
    trace: "retain-on-failure",
  },
  webServer: {
    command: "uv run python web/e2e/server.py",
    cwd: "..",
    url: "http://127.0.0.1:8010/healthz",
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
