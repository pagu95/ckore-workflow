import fs from 'node:fs';
import { test, expect, step, recordCreated, proofName } from 'proof-kit';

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

test('leaving the host and returning passes', async ({ page }) => {
  await page.goto('/leave');
  await step('bounce through the other host', async () => {
    await page.locator('#bounce').click();
    await expect(page.locator('h1')).toHaveText('Selftest page');
  });
});
