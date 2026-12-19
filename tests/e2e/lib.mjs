// Shared helpers for the Bench E2E scripts.
import { chromium } from 'playwright';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

export const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
export const benchUrl = pathToFileURL(join(root, 'bench', 'index.html')).href;

export async function openBench(viewport = { width: 1500, height: 900 }) {
  const browser = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const page = await browser.newPage({ viewport });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('dialog', d => d.accept());
  await page.goto(benchUrl);
  return { browser, page, errors };
}
export async function load(page, rel) {
  await page.setInputFiles('input[type=file]', join(root, rel));
  await page.waitForFunction(() => STATE.model && STATE.diag);
}
export function checker() {
  let failed = 0;
  const check = (ok, msg) => { if (ok) console.log('ok   ' + msg); else { failed++; console.log('FAIL ' + msg); } };
  return { check, get failed() { return failed; } };
}
