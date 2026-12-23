import { test, expect } from '../support/fixtures.js';
import { runtime } from '../support/runtime.js';

test('serves the isolated backend and protects the workspace', async ({ page, request }) => {
  const health = await request.get('http://127.0.0.1:8100/healthz');

  expect(health.ok()).toBe(true);
  expect(await health.json()).toMatchObject({
    ok: true,
    database: 'unchecked; use /readyz',
    environment: 'test',
    config: { llm_mode: 'none', debug: false },
  });

  const readiness = await request.get('http://127.0.0.1:8100/readyz');
  expect(readiness.ok()).toBe(true);
  expect(await readiness.json()).toEqual({ ok: true });

  await page.goto('/');
  await expect(page).toHaveURL(`${runtime.frontendUrl}/login`);
  await expect(page.getByRole('button', { name: 'Login' })).toBeVisible();

  // The workspace only ever calls its own origin, which hands /api to the backend.
  const proxied = await page.evaluate(async () => {
    const response = await fetch('/api/auth/demo-account');
    return { body: await response.json(), status: response.status };
  });
  expect(proxied).toMatchObject({ status: 200, body: { enabled: true } });
});

test('does not run injected scripts or send data to other sites', async ({ browser }) => {
  // A page of its own: every blocked attempt is a console error, which the
  // shared diagnostics would report as a failure.
  const context = await browser.newContext({ baseURL: runtime.frontendUrl });
  try {
    const page = await context.newPage();
    const response = await page.goto('/login');
    expect(response?.headers()['content-security-policy']).toContain("'nonce-");
    expect(response?.headers()['x-frame-options']).toBe('DENY');
    await expect(page.getByRole('button', { name: 'Login' })).toBeEnabled();

    const outcome = await page.evaluate(async (backend) => {
      const holder = document.createElement('div');
      holder.innerHTML = '<img src="/missing" onerror="window.injected = true">';
      document.body.appendChild(holder);
      const script = document.createElement('script');
      script.textContent = 'window.injected = true';
      document.body.appendChild(script);
      await new Promise((resolve) => {
        holder.querySelector('img')?.addEventListener('error', () => setTimeout(resolve, 100));
      });
      const sent = await fetch(backend).then(() => true, () => false);
      return { injected: 'injected' in window, sent };
    }, `${new URL(runtime.apiUrl).origin}/healthz`);

    expect(outcome).toEqual({ injected: false, sent: false });
  } finally {
    await context.close();
  }
});
