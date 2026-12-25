import { chromium } from 'playwright';
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
const browser = await chromium.launch(),
  origin = 'http://127.0.0.1:8501',
  base = origin + '/clinical/',
  api = base + 'api/v1/';
const raw = readFileSync(0, 'utf8'),
  stats = {},
  all = [0, 1, 2, 3, 4];
async function time(k, fn) {
  const t = performance.now(),
    r = await fn();
  (stats[k] ??= []).push(performance.now() - t);
  return r;
}
async function call(p, path, data, extra = {}, expected = [200, 202, 204]) {
  const r = await p.request.fetch(api + path, {
    headers: { Origin: origin, ...p.h, ...extra },
    method: data ? 'POST' : 'GET',
    data,
  });
  if (!expected.includes(r.status()))
    throw Error(path + ' ' + r.status() + ' ' + (await r.text()).slice(0, 180));
  return r.status() === 204 ? null : r.json();
}
const parallel = (f) => Promise.all(all.map(f));
async function signIn(i) {
  const p = await browser.newPage();
  p.setDefaultTimeout(45000);
  await p.goto(base);
  await p.locator('#username').fill(i ? 'user' + i : 'sample');
  await p.locator('#password').fill('synthetic-only');
  const response = p.waitForResponse((r) => r.url().endsWith('/session/login'));
  await p.locator('button[type=submit]').click();
  assert.equal((await response).status(), 204);
  await p.locator('.clinical-entry').click();
  await p.waitForURL(base + '**');
  return p;
}
try {
  const started = Date.now();
  const pages = await parallel(async (i) => {
    const p = await signIn(i);
    const payload = Buffer.from(raw.replaceAll('P101', 'P' + (301 + i)));
    await p
      .locator('input[type=file]')
      .first()
      .setInputFiles({ name: 'same.csv', mimeType: 'text/csv', buffer: payload });
    await p.getByLabel('第 1 行数量', { exact: true }).waitFor();
    const b = (await call(p, 'batches'))[0];
    p.h = { 'X-ALDS-Batch': b.id, 'X-ALDS-Token': (await call(p, 'session')).token };
    const d = await call(p, 'datasets');
    Object.assign(p.h, { 'X-ALDS-Revision': '1', 'X-ALDS-Master': d.master_revision });
    assert.equal((await call(p, 'orders')).rows[0].plan_id, 'P' + (301 + i));
    const r = await p.request.post(api + 'orders/import', {
      headers: { Origin: origin, ...p.h },
      multipart: { file: { name: 'second.csv', mimeType: 'text/csv', buffer: Buffer.from(raw) } },
    });
    p.other = (await r.json()).batch_id;
    assert(p.other);
    return p;
  });
  console.log('five contexts, same file name OK');
  const jobs = await parallel(async (i) => {
    const p = pages[i],
      wait = p.waitForResponse(
        (r) => r.url().endsWith('/calculation-jobs') && r.request().method() === 'POST',
      );
    await p.getByRole('button', { name: /开始执行测算/ }).click();
    const res = await wait;
    assert.equal(res.status(), 202);
    return res.json();
  });
  assert.equal(new Set(jobs.map((j) => j.id)).size, 5);
  const url = 'calculation-jobs/';
  await call(pages[1], url + jobs[0].id, null, {}, [404]);
  await call(pages[1], url + jobs[0].id + '/cancel', {}, {}, [404]);
  const h = await Promise.all(pages.slice(0, 2).map((p) => call(p, 'governance/master/quotes')));
  const changes = h.map((x) => ({
    action: 'disable',
    target: Object.keys(x.active)[0],
    revision: x.revision,
  }));
  const previews = await Promise.all(
    changes.map((x, i) => call(pages[i], 'governance/master/quotes/preview', x)),
  );
  const statuses = await Promise.all(
    changes.map(async (x, i) =>
      (
        await pages[i].request.post(api + 'governance/master/quotes/publish', {
          headers: { Origin: origin, ...pages[i].h },
          data: { ...x, preview: previews[i].preview },
        })
      ).status(),
    ),
  );
  assert.deepEqual(statuses.sort(), [200, 409]);
  console.log('two writers OK');
  await parallel(async (i) => {
    const p = pages[i];
    for (let k = 0; k < 20; k++) {
      await time('query', () => call(p, 'calculation-jobs'));
      const data = await time('switch', () =>
        call(p, 'orders', null, { 'X-ALDS-Batch': k % 2 ? p.h['X-ALDS-Batch'] : p.other }),
      );
      assert.equal(data.rows[0].plan_id, k % 2 ? 'P' + (301 + i) : 'P101');
    }
  });
  // A fresh context has neither the original cookie nor any tab storage.
  const old = pages[4];
  await old.context().close();
  // The disposable gateway limits login bursts. Allow one more login slot.
  await new Promise((resolve) => setTimeout(resolve, Math.max(0, started + 6500 - Date.now())));
  const fresh = await signIn(4);
  fresh.h = { ...old.h, 'X-ALDS-Token': (await call(fresh, 'session')).token };
  pages[4] = fresh;
  assert.deepEqual(
    (await call(fresh, 'calculation-jobs')).map((j) => j.id),
    [jobs[4].id],
  );
  const results = await parallel(async (i) => {
    const p = pages[i];
    let s;
    for (let k = 0; k < 900; k++) {
      s = await call(p, url + jobs[i].id);
      if (s.status === 'succeeded') break;
      assert(['queued', 'running'].includes(s.status), s.status);
      await p.waitForTimeout(150);
    }
    assert.equal(s.status, 'succeeded');
    assert(s.stale);
    const r = await call(p, 'simulations/' + s.id);
    assert(r.orders.some((o) => o.order_id.includes('P' + (301 + i))));
    return s;
  });
  results.sort((a, b) => a.created - b.created);
  for (let i = 1; i < 5; i++) assert(results[i].started >= results[i - 1].finished);
  console.log(
    'fifo',
    results.map((j) => [j.started - j.created, j.finished - j.started, j.finished - j.created]),
  );
  await parallel(async (i) => {
    const p = pages[i];
    p.h['X-ALDS-Master'] = (await call(p, 'datasets')).master_revision;
    for (let k = 0; k < 20; k++) {
      const j = await time('submit', () =>
        call(
          p,
          'calculation-jobs',
          { parameters: { suppliers: ['S1', 'S2'] } },
          { 'Idempotency-Key': 'p6-' + k },
        ),
      );
      await call(p, url + j.id + '/cancel', {});
      await time('page', async () => {
        const res = await p.goto(base + 'data-preparation', { waitUntil: 'domcontentloaded' });
        assert(res.ok());
        await p.getByRole('heading', { name: '新建发运装箱与比价决策' }).first().waitFor();
      });
      await time('idle', () => call(p, 'datasets'));
    }
  });
  console.log(JSON.stringify(stats));
  for (const [name, values] of Object.entries(stats)) {
    assert.equal(values.length, 100);
    const p95 = values.sort((a, b) => a - b)[94];
    console.log(name, values.length, p95);
    assert(p95 <= (['query', 'switch'].includes(name) ? 2000 : 1000), name + ' P95 ' + p95);
  }
} finally {
  await browser.close();
}
