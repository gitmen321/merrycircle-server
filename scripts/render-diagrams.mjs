import { readdirSync, mkdirSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { resolve } from 'node:path';
process.chdir(new URL('../', import.meta.url).pathname.replace(/^\/(\w:)/, '$1'));
mkdirSync('docs/architecture/images', { recursive: true });
for (const file of readdirSync('docs/architecture/mermaid').filter(f => f.endsWith('.mmd'))) {
  for (const format of ['svg', 'png']) {
    const result = spawnSync(process.execPath, [resolve('../frontend/node_modules/@mermaid-js/mermaid-cli/src/cli.js'),
      '-i', `docs/architecture/mermaid/${file}`, '-o', `docs/architecture/images/${file.replace('.mmd', `.${format}`)}`,
      '-p', 'scripts/puppeteer.json', '-b', '#FFFBF4', '--size', '1600', '-s', '1.5'], { stdio: 'inherit' });
    if (result.status !== 0) process.exit(result.status ?? 1);
  }
}
