import { test as base, expect, type Page, type TestInfo } from '@playwright/test';

export { expect };

// step() and recordCreated() are called from spec bodies without fixtures, so the fixture parks the page, test info
// and the off-host state here. `off.url` is set while the main frame sits on a host other than `expectedHost`.
let current: { page: Page; info: TestInfo; expectedHost?: string; off: { url?: string } } | undefined;

// Title of the step() being run, for measure().
let stepTitle: string | undefined;

function signinNeeded(url: string, expectedHost: string): Error {
  return new Error(`PROOF_SIGNIN_NEEDED: ${url} is not on ${expectedHost}; sign in with signin.mjs and run again`);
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
