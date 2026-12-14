import { test as base, expect, type Page, type TestInfo } from '@playwright/test';

export { expect };

// step() and recordCreated() are called from spec bodies without fixtures, so the fixture parks the page and test info here.
let current: { page: Page; info: TestInfo } | undefined;

function signinNeeded(url: string, expectedHost: string): Error {
  return new Error(`PROOF_SIGNIN_NEEDED: ${url} is not on ${expectedHost}; sign in with signin.mjs and run again`);
}

export const test = base.extend({
  page: async ({ page, baseURL }, use, testInfo) => {
    current = { page, info: testInfo };
    const expectedHost = baseURL ? new URL(baseURL).host : undefined;
    let offHost: string | undefined;
    const check = () => {
      const url = page.url();
      if (!expectedHost || url === 'about:blank') return;
      if (new URL(url).host !== expectedHost) offHost = url;
    };
    page.on('framenavigated', (frame) => {
      if (frame === page.mainFrame()) check();
    });
    const realGoto = page.goto.bind(page);
    page.goto = async (...args: Parameters<typeof realGoto>) => {
      const response = await realGoto(...args);
      check();
      if (offHost) {
        const url = offHost;
        offHost = undefined;
        throw signinNeeded(url, expectedHost!);
      }
      return response;
    };
    await use(page);
    if (offHost) throw signinNeeded(offHost, expectedHost!);
  },
});

export async function step<T>(title: string, fn: () => Promise<T>): Promise<T> {
  return test.step(title, async () => {
    const result = await fn();
    const { page, info } = current!;
    await info.attach(`screenshot: ${title}`, { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });
    return result;
  });
}

export function proofName(label: string): string {
  const d = new Date();
  const ymd = `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}`;
  return `proof-${ymd}-${label}`;
}

export async function recordCreated(kind: string, name: string): Promise<void> {
  await current!.info.attach('created', { body: JSON.stringify({ kind, name }), contentType: 'application/json' });
}
