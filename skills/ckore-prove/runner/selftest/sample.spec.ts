import { test, expect, step, recordCreated, proofName } from 'proof-kit';

test('step screenshot and created record', async ({ page }) => {
  await step('open the page', async () => {
    await page.goto('/');
    await expect(page.locator('h1')).toHaveText('Selftest page');
  });
  await recordCreated('item', proofName('selftest'));
});

test('off-host redirect asks for sign-in', async ({ page }) => {
  await expect(page.goto('/redirect')).rejects.toThrow(/PROOF_SIGNIN_NEEDED/);
});
