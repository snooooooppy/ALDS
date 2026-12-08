import { expect, test } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const fixture = (relative: string) =>
  path.resolve(here, "../../tests/fixtures", relative);

test("登录 → 导入 → 模拟 → 改票 → 放行 → 导出", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("用户名").fill("e2e-admin");
  await page.getByLabel("口令").fill("e2e-password");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByRole("heading", { name: "发运工作台" })).toBeVisible();

  const inputs = page.locator('input[type="file"]');
  await expect(inputs).toHaveCount(9);

  await inputs.nth(0).setInputFiles(fixture("e2e_orders.csv"));
  await inputs.nth(1).setInputFiles(fixture("data/quotes_v2/分配报价_S1_生生物流.csv"));
  await inputs.nth(1).setInputFiles(fixture("data/quotes_v2/分配报价_S2_中集冷云.csv"));
  await inputs.nth(2).setInputFiles(fixture("data/箱型几何规格.csv"));
  await inputs.nth(3).setInputFiles(fixture("data/产品体积主数据.csv"));
  await inputs.nth(4).setInputFiles(fixture("data/分配模拟容量矩阵.csv"));
  await inputs.nth(5).setInputFiles(fixture("data/区域字典.csv"));
  await inputs.nth(6).setInputFiles(fixture("data/业务温区字典.csv"));
  await inputs.nth(7).setInputFiles(fixture("data/温区允许箱型.csv"));
  await inputs.nth(8).setInputFiles(fixture("data/分配模拟体积档映射.csv"));

  const next = page.getByRole("button", { name: "下一步：参数设置" });
  await expect(next).toBeEnabled({ timeout: 30_000 });
  await next.click();

  await page.getByRole("button", { name: "运行模拟" }).click();
  await expect(page.getByRole("heading", { name: "逐票处理" })).toBeVisible({ timeout: 30_000 });

  await page.getByRole("button", { name: "处理" }).first().click();
  await expect(page.getByRole("heading", { name: "订单处理" })).toBeVisible();

  const choose = page.getByRole("button", { name: "选用" });
  const count = await choose.count();
  for (let index = 0; index < count; index += 1) {
    if (await choose.nth(index).isEnabled()) {
      await choose.nth(index).click();
      break;
    }
  }
  await page.waitForTimeout(1200);
  await page.getByRole("button", { name: "关闭" }).click();

  await page.getByRole("button", { name: "下一步：校验与导出" }).click();
  await page.getByPlaceholder("放行原因").fill("E2E 放行");
  await page.getByRole("button", { name: "放行当前修订" }).click();
  await expect(page.getByText(/已放行/).first()).toBeVisible({ timeout: 15_000 });

  const appointment = page.getByRole("button", { name: "导出预约单" });
  await expect(appointment).toBeEnabled({ timeout: 15_000 });
  const downloadPromise = page.waitForEvent("download");
  await appointment.click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toContain("预约单");
});
