// Signin check: node selftest/signin-check.mjs   (run from the runner dir; opens a Chrome window for a few seconds)
// Serves a fake app whose login page "signs in" by itself (localStorage, then an SPA route change away from /login),
// runs signin.mjs against it, and expects it to save and exit on its own, with no window closed by hand.
import http from 'node:http';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const runner = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const home = fs.mkdtempSync(path.join(os.tmpdir(), 'proof-signin-'));

const server = http.createServer((req, res) => {
  res.writeHead(200, { 'content-type': 'text/html' });
  if (req.url.startsWith('/login')) {
    return res.end(`<h1>Sign in</h1><script>setTimeout(() => {
      localStorage.setItem('session', 'token');
      history.pushState(null, '', '/app/home'); document.querySelector('h1').textContent = 'Home';
    }, 1000)</script>`);
  }
  res.end('<h1>App</h1>');
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const url = `http://127.0.0.1:${server.address().port}/login?next=/app`;

const child = spawn(process.execPath, ['signin.mjs', 'selftest', url], {
  cwd: runner, env: { ...process.env, CKORE_PROOF_HOME: home }, stdio: 'inherit',
});
const timer = setTimeout(() => child.kill(), 20_000);
const status = await new Promise((r) => child.on('exit', (code) => r(code)));
clearTimeout(timer);
server.close();

const problems = [];
if (status !== 0) problems.push(`signin.mjs exited ${status} (null = killed after 20s: it did not finish by itself)`);
const authFile = path.join(home, '.auth', 'selftest.json');
const state = fs.existsSync(authFile) ? JSON.parse(fs.readFileSync(authFile, 'utf8')) : undefined;
const saved = state?.origins?.some((o) => o.localStorage.some((i) => i.name === 'session' && i.value === 'token'));
if (!saved) problems.push('auth file has no session from localStorage');
fs.rmSync(home, { recursive: true, force: true });
console.log(problems.length ? `SIGNIN CHECK FAIL: ${problems.join('; ')}` : 'SIGNIN CHECK PASS');
process.exit(problems.length ? 1 : 0);
