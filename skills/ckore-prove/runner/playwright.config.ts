import { defineConfig } from '@playwright/test';
import * as fs from 'node:fs';
import * as path from 'node:path';

const proofDir = process.env.PROOF_DIR;
if (!proofDir) throw new Error('PROOF_DIR is not set');
const auth = process.env.PROOF_AUTH;

export default defineConfig({
  testDir: path.join(proofDir, 'specs'),
  outputDir: path.join(proofDir, 'test-results'),
  retries: 0,
  workers: 1,
  reporter: [
    ['json', { outputFile: path.join(proofDir, 'results.json') }],
    ['html', { outputFolder: path.join(proofDir, 'report'), open: 'never' }],
    ['list'],
  ],
  use: {
    baseURL: process.env.PROOF_BASE_URL,
    channel: 'chrome',
    storageState: auth && fs.existsSync(auth) ? auth : undefined,
    trace: 'on',
    video: 'on',
    screenshot: 'off',
  },
});
