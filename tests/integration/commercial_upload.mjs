import { chromium } from 'playwright';
import { createInterface } from 'node:readline';

const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  page.setDefaultTimeout(30000);
  await page.goto('http://127.0.0.1:8501/commercial/');
  await page.waitForURL('http://127.0.0.1:8501/');
  await page.getByLabel('用户名', { exact: true }).fill('sample');
  const input = createInterface({ input: process.stdin });
  console.log('ready');
  for await (const password of input) {
    if (!password) throw new Error('missing start signal');
    await page.locator('input[type=password]').fill('synthetic-only');
    await page.getByRole('button', { name: '登录' }).click();
    await page.locator('.commercial-entry').click();
    await page
      .locator('input[type=file]')
      .first()
      .setInputFiles({
        name: 'synthetic.csv',
        mimeType: 'text/csv',
        buffer: Buffer.from('order,qty\nexample,1\n'),
      });
    await page.getByText('synthetic.csv', { exact: true }).first().waitFor();
    break;
  }
} finally {
  await browser.close();
}
