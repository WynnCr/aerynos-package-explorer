// Runs before `pnpm dev`: the package data is generated, not committed, so a fresh clone has none.
import { existsSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const has = f => existsSync(join(root, 'static', 'data', f));

if (has('packages.json') && has('details/a.json')) process.exit(0);

console.log('No package data yet; generating it (this clones aerynOS/recipes, ~20 s)...');
if (!has('channels.json')) {
  // Optional: needs python3, libzstd and network access to cdn.aerynos.dev
  const r = spawnSync('python3', [join(root, 'scripts', 'fetch-channels.py')], { stdio: 'inherit' });
  if (r.status !== 0) console.warn('Could not fetch stream data; channel labels will be missing in dev.');
}
const gen = spawnSync('pnpm', ['generate-index'], { stdio: 'inherit', cwd: root });
process.exit(gen.status ?? 1);
