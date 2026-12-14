// node signin.mjs <target> <login url>
// Opens a visible Chrome at <login url>. The user signs in (SSO is fine); Claude never types a password.
// It finishes by itself once the window is back on the app's host and off the login page (PROOF_LOGIN_PATH, or the
// login url's own path), or when the user closes the window. The session is saved to
// ~/.claude/proofs/.auth/<target>.json.
import { chromium } from '@playwright/test';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const [target, url] = process.argv.slice(2);
if (!target || !url) {
  console.error('usage: node signin.mjs <target> <login url>');
  process.exit(2);
}
const proofHome = process.env.CKORE_PROOF_HOME ?? path.join(os.homedir(), '.claude', 'proofs');
const authFile = path.join(proofHome, '.auth', `${target}.json`);
fs.mkdirSync(path.dirname(authFile), { recursive: true });

const start = new URL(url);
const loginPath = (process.env.PROOF_LOGIN_PATH || start.pathname).replace(/\/$/, '');
// With a login path of "/" every page would count as the login page, so only closing the window ends the wait.
const onLoginPage = (p) => !loginPath || p === loginPath || p.startsWith(`${loginPath}/`);

const existing = fs.existsSync(authFile) ? authFile : undefined;
const browser = await chromium.launch({ channel: 'chrome', headless: false });
const context = await browser.newContext({ storageState: existing });
const page = await context.newPage();
await page.goto(url);
console.log('Sign in in the opened window. It closes by itself once you are in (or close it yourself). Waiting...');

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
const inApp = (u) => {
  const now = new URL(u);
  return now.host === start.host && !onLoginPage(now.pathname);
};
const signedIn = await new Promise((resolve) => {
  browser.on('disconnected', () => resolve(false));
  context.on('page', (p) => p.on('close', () => { if (context.pages().length === 0) resolve(false); }));
  page.on('close', () => { if (context.pages().length === 0) resolve(false); });
  page.on('framenavigated', (frame) => { if (frame === page.mainFrame() && inApp(frame.url())) resolve(true); });
  // A still-valid saved session may have left the login page during the first load already.
  if (inApp(page.url())) resolve(true);
});
clearInterval(timer);
// The app writes its session (localStorage, cookies) around the route change; give it a moment before the last save.
if (signedIn) await page.waitForTimeout(1500).catch(() => {});
await save();
await browser.close().catch(() => {});
console.log(saved ? `SAVED ${authFile}` : 'NOT SAVED: nothing to save');
process.exit(saved ? 0 : 1);
