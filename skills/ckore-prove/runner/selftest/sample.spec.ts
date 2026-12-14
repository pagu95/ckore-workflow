import fs from 'node:fs';
import { test, expect, step, measure, recordCreated, proofName } from 'proof-kit';

test('step screenshot and created record', async ({ page }) => {
  await step('open the "page" / α', async () => {
    await page.goto('/');
    await expect(page.locator('h1')).toHaveText('Selftest page');
  });
  const shot = test.info().attachments.find((a) => a.name === 'screenshot: open the "page" / α');
  expect(shot?.path).toBeTruthy();
  expect(shot?.body).toBeUndefined();
  expect(shot?.contentType).toBe('image/png');
  expect(fs.readFileSync(shot!.path!).subarray(1, 4).toString()).toBe('PNG');
  await recordCreated('item', proofName('selftest'));
});

const pngHeight = (file: string) => fs.readFileSync(file).readUInt32BE(20);

test('step screenshots are viewport sized unless fullPage', async ({ page }) => {
  await page.goto('/');
  const viewportHeight = page.viewportSize()!.height;
  expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBeGreaterThan(viewportHeight);
  await step('default shot', async () => {});
  await step('full page shot', async () => {}, { fullPage: true });
  const shot = (n: string) => test.info().attachments.find((a) => a.name === `screenshot: ${n}`)!.path!;
  expect(pngHeight(shot('default shot'))).toBe(viewportHeight);
  expect(pngHeight(shot('full page shot'))).toBeGreaterThan(viewportHeight);
});

test('measure attaches under the step title', async ({ page }) => {
  await page.goto('/');
  await step('measure a value', async () => {
    await measure('padding', '45px');
    await measure('count', 3);
  });
  const all = test.info().attachments.filter((a) => a.name === 'measured: measure a value');
  expect(all.map((a) => JSON.parse(a.body!.toString()))).toEqual([
    { label: 'padding', value: '45px' },
    { label: 'count', value: 3 },
  ]);
  expect(all[0].contentType).toBe('application/json');
  await expect(measure('x', 'y')).rejects.toThrow(/inside a step/);
});

test('off-host redirect asks for sign-in', async ({ page }) => {
  await expect(page.goto('/redirect')).rejects.toThrow(/PROOF_SIGNIN_NEEDED/);
});

test('failing step after a click landed off-host asks for sign-in', async ({ page }) => {
  await page.goto('/leave');
  await expect(
    step('click through to the other host', async () => {
      await page.locator('#stuck').click();
      await expect(page.locator('h1')).toHaveText('Selftest page', { timeout: 1500 });
    }),
  ).rejects.toThrow(/PROOF_SIGNIN_NEEDED/);
});

test('a same-host login page (PROOF_LOGIN_PATH) asks for sign-in', async ({ page }) => {
  await page.goto('/guarded');
  await expect(
    step('open the guarded page', async () => {
      await expect(page.locator('h1')).toHaveText('Selftest page', { timeout: 1500 });
    }),
  ).rejects.toThrow(/PROOF_SIGNIN_NEEDED: .*\/login/);
});

test('opening the login page on purpose passes', async ({ page }) => {
  await step('open the login page', async () => {
    await page.goto('/login');
    await expect(page.locator('h1')).toHaveText('Selftest page');
  });
});

test('a path that only starts like the login path is not the login page', async ({ page }) => {
  await page.goto('/login-help');
  await expect(
    step('fail on a page that is not the login page', async () => {
      await expect(page.locator('h1')).toHaveText('Nope', { timeout: 500 });
    }),
  ).rejects.toThrow(/toHaveText/);
});

test('leaving the host and returning passes', async ({ page }) => {
  await page.goto('/leave');
  await step('bounce through the other host', async () => {
    await page.locator('#bounce').click();
    await expect(page.locator('h1')).toHaveText('Selftest page');
  });
});
