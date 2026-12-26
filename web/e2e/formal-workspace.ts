import { type APIRequestContext } from '@playwright/test';

// Local Playwright contexts share a single desktop workspace across spec files.
export async function exitSample({ request }: { request: APIRequestContext }) {
  const { token } = await (await request.get('/api/v1/session')).json();
  const reset = await request.delete('/api/v1/orders/sample', {
    headers: { 'X-ALDS-Token': token },
  });
  if (!reset.ok()) throw new Error(await reset.text());
}
