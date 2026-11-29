/**
 * Browser smoke test against the built site (run `pnpm build` first). Starts `vite preview`,
 * drives a real Chromium through the main flows, and fails on any broken step, console error,
 * failed request or accessibility violation (axe).
 *
 *   pnpm smoke                       # site built with the default base path
 *   BASE_PATH=/repo/ pnpm smoke      # site built for GitHub Pages
 */
import { spawn } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const axeSource = readFileSync(createRequire(import.meta.url).resolve('axe-core/axe.min.js'), 'utf-8');
const base = (process.env.BASE_PATH || '/').replace(/\/?$/, '/');
const port = 4173;
const site = `http://localhost:${port}${base}`;
const index = JSON.parse(readFileSync(join(root, 'dist', 'data', 'packages.json'), 'utf-8'));

let failures = 0;
const ok = (label) => console.log(`  ok    ${label}`);
const fail = (label, detail = '') => { failures++; console.log(`  FAIL  ${label}${detail ? ` (${detail})` : ''}`); };
const check = (label, cond, detail) => (cond ? ok(label) : fail(label, detail));

// Run vite directly (not through pnpm) so that killing the process really stops the server.
const viteBin = join(dirname(createRequire(import.meta.url).resolve('vite/package.json')), 'bin', 'vite.js');
const alreadyUp = await fetch(site).then(() => true, () => false);
if (alreadyUp) {
  console.error(`Something is already serving ${site}; stop it first so the test checks the fresh build.`);
  process.exit(1);
}
const server = spawn(process.execPath, [viteBin, 'preview', '--port', String(port), '--strictPort'], { cwd: root, stdio: 'ignore' });
const stop = () => server.kill();
process.on('exit', stop);

async function waitForServer() {
  for (let i = 0; i < 50; i++) {
    try { if ((await fetch(site)).ok) return; } catch { /* not up yet */ }
    await new Promise(r => setTimeout(r, 200));
  }
  throw new Error(`preview server did not start at ${site}`);
}

async function axe(page, label) {
  await page.evaluate(axeSource);
  const result = await page.evaluate(() => axe.run(document, { runOnly: ['wcag2a', 'wcag2aa', 'wcag21aa', 'best-practice'] }));
  check(`${label}: no accessibility violations`, result.violations.length === 0,
    result.violations.map(v => `${v.id} x${v.nodes.length}`).join(', '));
}

try {
  await waitForServer();
  const browser = await chromium.launch();
  for (const scheme of ['light', 'dark']) {
    console.log(`\n${scheme} mode`);
    const page = await (await browser.newContext({ colorScheme: scheme })).newPage();
    const problems = [];
    page.on('pageerror', e => problems.push(`page error: ${e.message}`));
    page.on('console', m => { if (m.type() === 'error') problems.push(`console: ${m.text()}`); });
    page.on('requestfailed', r => problems.push(`request failed: ${r.url()}`));
    page.on('response', r => { if (r.status() >= 400) problems.push(`HTTP ${r.status()}: ${r.url()}`); });

    // Home and search
    await page.goto(site);
    const search = page.locator('input[type=search], input[type=text]').first();
    await search.waitFor();
    await page.locator('a[href^="#/package/"]').first().waitFor();
    ok('home loads the index');
    await axe(page, 'home');

    await search.fill('nano');
    await page.waitForTimeout(400);
    check('search result for nano', await page.locator('a[href="#/package/nano"]').count() > 0);
    check('search is in the URL', (await page.evaluate(() => location.hash)).includes('q=nano'));

    // Reload restores the search
    await page.reload();
    await page.locator('input[type=search], input[type=text]').first().waitFor();
    check('reload restores the search', (await page.locator('input[type=search], input[type=text]').first().inputValue()) === 'nano');

    // Package page: details load lazily
    await page.goto(`${site}#/package/nano`);
    await page.locator('button', { hasText: 'Build steps' }).first().waitFor();
    check('package page has build steps (details loaded)', true);
    check('no stuck "Loading…"', !(await page.locator('main').innerText()).includes('Loading…'));
    await axe(page, 'package page');

    // Another letter's shard, picked from the index so the test doesn't depend on one package
    const other = index.packages.find(p => p.letter !== 'n' && p.upstreams === undefined);
    await page.goto(`${site}#/package/${other.name}`);
    await page.getByText(other.name).first().waitFor();
    await page.waitForTimeout(500);
    check(`package page for ${other.name} loads`, !(await page.locator('main').innerText()).includes('Could not load'));

    // Categories
    await page.goto(`${site}#/categories`);
    await page.locator('a[href^="#/categories/"]').first().click();
    await page.locator('a[href^="#/package/"]').first().waitFor();
    ok('category page lists packages');
    await axe(page, 'category page');

    await page.goto(`${site}#/about`);
    await axe(page, 'about page');

    check('no console errors, failed requests or HTTP errors', problems.length === 0, problems.slice(0, 3).join(' | '));
  }
  await browser.close();
} catch (e) {
  fail('smoke test crashed', e.message);
} finally {
  stop();
}

console.log(failures ? `\n${failures} check(s) failed` : '\nall checks passed');
process.exit(failures ? 1 : 0);
