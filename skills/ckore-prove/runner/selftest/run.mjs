// Selftest: node selftest/run.mjs [scratchDir]   (run from the runner dir after setup.ps1 / npm install)
// Serves a static page on 127.0.0.1, runs sample.spec.ts through the real config, then checks results.json.
import http from 'node:http';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const runner = path.dirname(here);
const proofDir = path.resolve(process.argv[2] ?? fs.mkdtempSync(path.join(os.tmpdir(), 'proof-selftest-')));
fs.rmSync(proofDir, { recursive: true, force: true });
fs.mkdirSync(path.join(proofDir, 'specs'), { recursive: true });
fs.copyFileSync(path.join(here, 'sample.spec.ts'), path.join(proofDir, 'specs', 'sample.spec.ts'));
// Specs import 'proof-kit'; this maps it to the runner's copy.
fs.writeFileSync(path.join(proofDir, 'tsconfig.json'), JSON.stringify({
  compilerOptions: { baseUrl: '.', paths: { 'proof-kit': [path.join(runner, 'proof-kit.ts').replace(/\\/g, '/')] } },
}));

const server = http.createServer((req, res) => {
  if (req.url === '/redirect') {
    res.writeHead(302, { location: `http://localhost:${server.address().port}/` });
    return res.end();
  }
  const other = `http://localhost:${server.address().port}`;
  res.writeHead(200, { 'content-type': 'text/html' });
  if (req.url === '/leave') return res.end(`<a id="stuck" href="${other}/stuck">stuck</a> <a id="bounce" href="${other}/bounce">bounce</a>`);
  if (req.url === '/stuck') return res.end('<h1>Other host</h1>');
  // A guarded page that, after load, sends you to a login page on the same host from script, as an SPA router does.
  if (req.url === '/guarded') return res.end(`<h1>Loading</h1><script>setTimeout(() => { history.replaceState(null, '', '/login?next=/guarded'); document.querySelector('h1').textContent = 'Sign in'; }, 200)</script>`);
  // Lands on the other host, then returns to the expected one from script.
  if (req.url === '/bounce') return res.end(`<script>location.href = 'http://127.0.0.1:${server.address().port}/'</script>`);
  res.end('<h1>Selftest page</h1><div style="height:3000px"></div>');
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));

const env = { ...process.env, PROOF_DIR: proofDir, PROOF_BASE_URL: `http://127.0.0.1:${server.address().port}`, PROOF_LOGIN_PATH: '/login' };
const npx = process.platform === 'win32' ? 'npx.cmd' : 'npx';
// Async spawn: a sync one would block this process's event loop, and with it the server.
const run = await new Promise((resolve) => {
  spawn(npx, ['playwright', 'test'], { cwd: runner, env, stdio: 'inherit', shell: process.platform === 'win32' })
    .on('exit', (status) => resolve({ status }));
});
server.close();

const problems = [];
if (run.status !== 0) problems.push(`playwright exited ${run.status}`);
let results = {};
try { results = JSON.parse(fs.readFileSync(path.join(proofDir, 'results.json'), 'utf8')); } catch { problems.push('results.json missing'); }
const names = [];
const walk = (suite) => {
  for (const spec of suite.specs ?? []) for (const t of spec.tests) for (const r of t.results) for (const a of r.attachments ?? []) names.push(a.name);
  for (const s of suite.suites ?? []) walk(s);
};
for (const s of results.suites ?? []) walk(s);
if (!names.includes('screenshot: open the "page" / α')) problems.push('no attachment "screenshot: open the "page" / α"');
if (!names.includes('created')) problems.push('no attachment "created"');
if (!names.includes('measured: measure a value')) problems.push('no attachment "measured: measure a value"');

console.log(problems.length ? `SELFTEST FAIL: ${problems.join('; ')}` : 'SELFTEST PASS');
console.log(`results: ${path.join(proofDir, 'results.json')}`);
process.exit(problems.length ? 1 : 0);
