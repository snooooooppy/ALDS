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
  await expect(page.getByRole("heading", { name: "发运工作台", exact: true })).toBeVisible();

  await expect(page.getByRole("heading", { name: "发货前，先算三件事" })).toBeVisible();
  await page.getByRole("button", { name: "查看指引" }).click();
  await expect(page.getByRole("dialog", { name: "新手指南" })).toBeVisible();
  await page.getByRole("button", { name: "关闭", exact: true }).click();
  await page.getByRole("button", { name: "开始交互导览" }).click();
  const tour = page.getByRole("dialog");
  await expect(tour).toBeVisible();
  await tour.getByRole("button", { name: "下一步" }).click();
  await expect(tour.getByRole("heading", { name: "四步走完一次发货" })).toBeVisible();
  await tour.getByRole("button", { name: "跳过" }).click();
  await expect(page.getByRole("heading", { name: "发货前，先算三件事" })).toHaveCount(0);

  const inputs = page.locator('input[type="file"]');
  await expect(inputs).toHaveCount(10);
  const upload = (label: string) =>
    page
      .locator(".dataset-row")
      .filter({ hasText: label })
      .locator('input[type="file"]');

  await upload("待分析订单信息").setInputFiles(fixture("e2e_orders.csv"));
  const quotes = upload("供应商报价");
  await quotes.setInputFiles(fixture("data/quotes_v2/分配报价_S1_生生物流.csv"));
  await quotes.setInputFiles(fixture("data/quotes_v2/分配报价_S2_中集冷云.csv"));
  await upload("箱型规格").setInputFiles(fixture("data/箱型几何规格.csv"));
  await upload("产品体积主数据").setInputFiles(fixture("data/产品体积主数据.csv"));
  await upload("产品&箱型适配矩阵").setInputFiles(fixture("data/分配模拟容量矩阵.csv"));
  await upload("区域字典").setInputFiles(fixture("data/区域字典.csv"));
  await upload("业务温区字典").setInputFiles(fixture("data/业务温区字典.csv"));
  await upload("温区允许箱型").setInputFiles(fixture("data/温区允许箱型.csv"));
  await upload("体积档映射").setInputFiles(fixture("data/分配模拟体积档映射.csv"));

  const next = page.getByRole("button", { name: "下一步：参数设置" });
  await expect(next).toBeEnabled({ timeout: 30_000 });
  await next.click();

  await page.getByRole("button", { name: "运行模拟" }).click();
  await expect(page.getByRole("heading", { name: "逐单处理" })).toBeVisible({ timeout: 30_000 });

  await page.getByRole("button", { name: "订单明细", exact: true }).first().click();
  const details = page.getByRole("table", { name: "订单品规与装箱明细" });
  await expect(details.getByRole("columnheader", { name: "药物SAP编码" })).toBeVisible();
  await expect(details.locator("tbody tr").first()).toBeVisible();
  await page.getByText("查看原始订单全部 35 列").click();
  await expect(page.getByRole("columnheader", { name: "Backup联系方式" })).toBeVisible();
  await page.getByRole("button", { name: "收起明细" }).click();

  await page.getByRole("button", { name: "查看方案" }).first().click();
  await expect(page.getByRole("heading", { name: "方案与改箱" })).toBeVisible();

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
  await page.getByRole("button", { name: "运行校验" }).click();
  await expect(page.getByText("内置回归检查 8/8")).toBeVisible();
  await page.getByPlaceholder("放行原因").fill("E2E 放行");
  await page.getByRole("button", { name: "放行这批结果" }).click();
  await expect(page.getByText(/已放行/).first()).toBeVisible({ timeout: 15_000 });

  const appointment = page.getByRole("button", { name: "导出预约单" });
  await expect(appointment).toBeEnabled({ timeout: 15_000 });
  const downloadPromise = page.waitForEvent("download");
  await appointment.click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toContain("预约单");
  await page.locator(".flow-rail button").filter({ hasText: "参数设置" }).click();
  await page.getByLabel("装箱折扣 α").fill("0.75");
  await page.locator(".flow-rail button").filter({ hasText: "校验与导出" }).click();
  await expect(page.getByRole("button", { name: "导出预约单" })).toBeDisabled();
  await page.getByRole("button", { name: "恢复批次参数" }).click();
  await expect(page.getByRole("button", { name: "导出预约单" })).toBeEnabled();
});

test("数据准备：示例 / 模板 / 预览 / 编辑 / 列设置 / 供应商范围", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("用户名").fill("e2e-admin");
  await page.getByLabel("口令").fill("e2e-password");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByRole("heading", { name: "发运工作台" })).toBeVisible();

  await page.getByRole("button", { name: "载入示例数据" }).click();
  await expect(page.getByText("示例数据已载入")).toBeVisible({ timeout: 30_000 });
  const next = page.getByRole("button", { name: "下一步：参数设置" });
  await expect(next).toBeEnabled({ timeout: 30_000 });

  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "下载模板" }).first().click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toContain("待分析订单信息");

  await page.getByRole("button", { name: "预览" }).first().click();
  await expect(page.getByRole("heading", { name: /在线预览/ })).toBeVisible();
  await page.getByRole("button", { name: "关闭", exact: true }).click();

  await page.getByRole("button", { name: "编辑" }).first().click();
  await expect(page.getByRole("heading", { name: /在线编辑订单/ })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "提交人" })).toBeVisible();
  await page.getByRole("button", { name: "列设置" }).click();
  await expect(page.getByRole("heading", { name: "列显隐设置" })).toBeVisible();
  await page.locator(".column-list label").first().locator("input").uncheck();
  await page.getByRole("button", { name: "应用并记住" }).click();
  await expect(page.getByRole("columnheader", { name: "提交人" })).toHaveCount(0);
  await page.getByRole("button", { name: "取消", exact: true }).click();

  await next.click();
  await expect(page.getByRole("heading", { name: "供应商范围" })).toBeVisible();
  await expect(page.getByRole("button", { name: /S1 ·/ })).toBeVisible();
  await page.getByRole("button", { name: "清空" }).click();
  await page.getByRole("button", { name: "运行模拟" }).click();
  await expect(page.getByText("请至少选择一家供应商")).toBeVisible();
});

test("结果页：全选 / 批量供应商 / 批量保存", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("用户名").fill("e2e-admin");
  await page.getByLabel("口令").fill("e2e-password");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByRole("heading", { name: "发运工作台" })).toBeVisible();

  await page.getByRole("button", { name: "载入示例数据" }).click();
  await expect(page.getByText("示例数据已载入")).toBeVisible({ timeout: 30_000 });
  const next = page.getByRole("button", { name: "下一步：参数设置" });
  await expect(next).toBeEnabled({ timeout: 30_000 });
  await next.click();
  await page.getByRole("button", { name: "运行模拟" }).click();
  await expect(page.getByRole("heading", { name: "批量处理" })).toBeVisible({
    timeout: 30_000,
  });

  await page.getByRole("button", { name: "全选", exact: true }).click();
  await expect(page.getByText("已选 10 / 10")).toBeVisible();
  await page.getByRole("button", { name: "展开", exact: true }).click();
  await page.getByLabel("批量供应商").selectOption("S2");
  await page.getByRole("button", { name: "应用供应商" }).click();
  await expect(page.getByText(/已应用 10/)).toBeVisible({ timeout: 15_000 });

  await expect(page.getByText(/批量预览成本/)).toBeVisible();
  await expect(page.getByRole("button", { name: "下一步：校验与导出" })).toBeDisabled();
  await page.getByRole("button", { name: "保存批量修改" }).click();
  await expect(page.getByText(/第 R1 版/)).toBeVisible({ timeout: 15_000 });
  await page.getByRole("button", { name: "批量逐段编辑" }).click();
  const editor = page.getByRole("dialog", { name: "批量逐段编辑" });
  const quantity = editor.getByRole("spinbutton", { name: / 箱数$/ }).first();
  await expect(quantity).toBeEnabled();
  await quantity.fill(String(Number(await quantity.inputValue()) + 1));
  await editor.getByRole("button", { name: "应用并计算" }).click();
  await expect(editor).toHaveCount(0);
  await expect(page.getByText(/批量预览成本/)).toBeVisible();
  await page.getByRole("button", { name: "取消预览" }).click();
  await expect(page.getByRole("button", { name: "下一步：校验与导出" })).toBeEnabled();
});

test("手动指定：选供应商 / 箱型 / 原因并放行", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("用户名").fill("e2e-admin");
  await page.getByLabel("口令").fill("e2e-password");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByRole("heading", { name: "发运工作台" })).toBeVisible();

  await page.getByRole("button", { name: "载入示例数据" }).click();
  await expect(page.getByText("示例数据已载入")).toBeVisible({ timeout: 30_000 });
  const next = page.getByRole("button", { name: "下一步：参数设置" });
  await expect(next).toBeEnabled({ timeout: 30_000 });
  await next.click();
  await page.getByRole("button", { name: "运行模拟" }).click();
  await expect(page.getByRole("heading", { name: "批量处理" })).toBeVisible({
    timeout: 30_000,
  });

  await page.getByRole("button", { name: "手动指定" }).first().click();
  await expect(page.getByRole("heading", { name: "手动指定 / 补价" })).toBeVisible();
  await page.getByLabel("原因（必填）").fill("E2E 手动指定");
  await page.getByRole("button", { name: "保存并生效" }).click();
  await expect(page.getByText(/第 R1 版/)).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("手动指定·已计入").first()).toBeVisible();
});

test("刷新后 CSRF 令牌自动恢复，写入请求不再 403", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("用户名").fill("e2e-admin");
  await page.getByLabel("口令").fill("e2e-password");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByRole("heading", { name: "发运工作台" })).toBeVisible();

  await page.getByRole("button", { name: "载入示例数据" }).click();
  await expect(page.getByText("示例数据已载入")).toBeVisible({ timeout: 30_000 });
  const next = page.getByRole("button", { name: "下一步：参数设置" });
  await expect(next).toBeEnabled({ timeout: 30_000 });

  await page.evaluate(() => sessionStorage.clear());
  await page.reload();
  await expect(page.getByRole("heading", { name: "发运工作台" })).toBeVisible();

  await page.getByRole("button", { name: "载入示例数据" }).click();
  await expect(next).toBeEnabled({ timeout: 30_000 });
  await expect(page.getByText("请求校验失败，请刷新页面后重试")).toHaveCount(0);
});
