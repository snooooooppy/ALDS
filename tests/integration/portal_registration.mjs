import { chromium } from 'playwright';
import assert from 'node:assert/strict';

const browser = await chromium.launch();
try {
  const page = await browser.newPage({
    ignoreHTTPSErrors: true,
    viewport: { width: 375, height: 740 },
  });
  const field = (name) => page.getByLabel(name, { exact: true });
  const click = (name) => page.getByRole('button', { name, exact: true }).click();
  await page.addInitScript(() => Object.defineProperty(AbortSignal, 'any', { value: undefined }));
  await page.goto(new URL('/clinical/', process.argv[2]).href);
  await page.getByRole('heading', { name: '登录智能物流门户' }).waitFor();
  assert.equal(new URL(page.url()).pathname, '/');
  assert.equal(await page.getByText(/1 小时后重新登录|暂时无法连接账号服务/).count(), 0);
  await field('用户名').fill('admin');
  await field('密码').fill('admin123');
  await click('登录');
  await click('admin · 退出登录');
  await click('注册账号');
  await field('用户名').fill('业务人员01');
  await field('密码').fill('synthetic-registration');
  await field('确认密码').fill('synthetic-mismatch');
  await click('确认注册');
  await page.getByText('两次输入的密码不一致').waitFor();
  await field('确认密码').fill('synthetic-registration');
  await click('确认注册');
  await page.getByRole('status').waitFor();
  assert.equal(await field('用户名').inputValue(), '业务人员01');
  assert.equal(await field('密码').inputValue(), '');
  await field('密码').fill('synthetic-registration');
  await click('登录');
  await page.locator('.commercial-entry').waitFor();
  await click('业务人员01 · 退出登录');
  await page.getByRole('button', { name: '注册账号' }).waitFor();
} finally {
  await browser.close();
}
