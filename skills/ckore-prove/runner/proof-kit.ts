import { test as base, expect, type Page, type TestInfo } from '@playwright/test';

export { expect };

// step() and recordCreated() are called from spec bodies without fixtures, so the fixture parks the page, test info
// and the off-host state here. `off.url` is set while the main frame sits on a host other than `expectedHost`.
let current: { page: Page; info: TestInfo; expectedHost?: string; off: { url?: string } } | undefined;

// Title of the step() being run, for measure().
let stepTitle: string | undefined;

// For apps that sign in on their own host (e.g. /admin/login). Only a failing step on that page means sign-in is
// needed: a spec may open the login page on purpose (sign-out, the login page itself).
const loginPath = process.env.PROOF_LOGIN_PATH || undefined;

function signinNeeded(url: string, expectedHost: string): Error {
  const where = new URL(url).host === expectedHost ? `is the login page (${loginPath})` : `is not on ${expectedHost}`;
  return new Error(`PROOF_SIGNIN_NEEDED: ${url} ${where}; sign in with signin.mjs and run again`);
}

function onLoginPage(url: string): boolean {
  if (!loginPath || url === 'about:blank') return false;
  const path = new URL(url).pathname;
  return path === loginPath || path.startsWith(`${loginPath.replace(/\/$/, '')}/`);
}

export const test = base.extend({
  page: async ({ page, baseURL }, use, testInfo) => {
    const expectedHost = baseURL ? new URL(baseURL).host : undefined;
    const off: { url?: string } = {};
    current = { page, info: testInfo, expectedHost, off };
    const check = () => {
      const url = page.url();
      if (!expectedHost || url === 'about:blank') return;
      off.url = new URL(url).host !== expectedHost ? url : undefined;
    };
    page.on('framenavigated', (frame) => {
      if (frame === page.mainFrame()) check();
    });
    const realGoto = page.goto.bind(page);
    page.goto = async (...args: Parameters<typeof realGoto>) => {
      const response = await realGoto(...args);
      check();
      if (off.url) {
        const url = off.url;
        off.url = undefined;
        throw signinNeeded(url, expectedHost!);
      }
      return response;
    };
    await use(page);
    if (off.url) throw signinNeeded(off.url, expectedHost!);
  },
});

export async function step<T>(title: string, fn: () => Promise<T>, opts: { fullPage?: boolean } = {}): Promise<T> {
  return test.step(title, async () => {
    const { page, info, expectedHost, off } = current!;
    let result: T;
    stepTitle = title;
    try {
      result = await fn();
    } catch (err) {
      if (off.url) {
        const url = off.url;
        off.url = undefined;
        throw signinNeeded(url, expectedHost!);
      }
      if (expectedHost && onLoginPage(page.url())) throw signinNeeded(page.url(), expectedHost);
      throw err;
    } finally {
      stepTitle = undefined;
    }
    const name = `screenshot: ${title}`;
    const file = info.outputPath(`${name.replace(/[^A-Za-z0-9._-]+/g, '_').slice(0, 80)}-${info.attachments.length}.png`);
    await page.screenshot({ fullPage: opts.fullPage ?? false, path: file });
    await info.attach(name, { path: file, contentType: 'image/png' });
    return result;
  });
}

export function proofName(label: string): string {
  const d = new Date();
  const ymd = `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}`;
  return `proof-${ymd}-${label}`;
}

export async function measure(label: string, value: string | number): Promise<void> {
  if (!stepTitle) throw new Error('measure() must be called inside a step()');
  await current!.info.attach(`measured: ${stepTitle}`, { body: JSON.stringify({ label, value }), contentType: 'application/json' });
}

export async function recordCreated(kind: string, name: string): Promise<void> {
  await current!.info.attach('created', { body: JSON.stringify({ kind, name }), contentType: 'application/json' });
}
