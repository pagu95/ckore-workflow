// node signin.mjs <target> <url>
// Opens a visible Chrome at <url>. The user signs in (SSO is fine); Claude never types a password.
// When the user closes the window, the session is saved to ~/.claude/proofs/.auth/<target>.json.
import { chromium } from '@playwright/test';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const [target, url] = process.argv.slice(2);
if (!target || !url) {
  console.error('usage: node signin.mjs <target> <url>');
  process.exit(2);
}
const proofHome = process.env.CKORE_PROOF_HOME ?? path.join(os.homedir(), '.claude', 'proofs');
const authFile = path.join(proofHome, '.auth', `${target}.json`);
fs.mkdirSync(path.dirname(authFile), { recursive: true });

const existing = fs.existsSync(authFile) ? authFile : undefined;
const browser = await chromium.launch({ channel: 'chrome', headless: false });
const context = await browser.newContext({ storageState: existing });
const page = await context.newPage();
await page.goto(url);
console.log('Sign in in the opened window, then close it. Waiting...');

// Keep the latest state while the window is open, so closing it (the last page or the browser) loses nothing.
let saved = false;
const save = async () => {
  try {
    await context.storageState({ path: authFile });
    saved = true;
  } catch {
    // context already gone; the last periodic save stands
  }
};
const timer = setInterval(save, 2000);
await new Promise((resolve) => {
  browser.on('disconnected', resolve);
  context.on('page', (p) => p.on('close', () => { if (context.pages().length === 0) resolve(); }));
  page.on('close', () => { if (context.pages().length === 0) resolve(); });
});
clearInterval(timer);
await save();
await browser.close().catch(() => {});
console.log(saved ? `SAVED ${authFile}` : 'NOT SAVED: nothing to save');
process.exit(saved ? 0 : 1);
