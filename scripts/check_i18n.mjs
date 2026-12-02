#!/usr/bin/env node
// Checks the interface translations: run with `node scripts/check_i18n.mjs` (also run by pytest).
//  1. en.js and zh-Hant.js have exactly the same keys, and matching {placeholders}.
//  2. Every literal key used in web/*.html (data-i18n*) and web/assets/js (t('…'), arrays) exists.
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';

const root = new URL('..', import.meta.url).pathname;
const web = join(root, 'web');
const loadCatalog = async (file) => {
  const source = readFileSync(join(web, 'assets/js/i18n', file), 'utf8');
  return (await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`)).default;
};

const flatten = (node, prefix = '', out = new Map()) => {
  for (const [key, value] of Object.entries(node)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (value && typeof value === 'object') flatten(value, path, out);
    else out.set(path, value);
  }
  return out;
};
const placeholders = (value) => (typeof value === 'string' ? [...value.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort() : null);

const problems = [];
const catalogs = { en: flatten(await loadCatalog('en.js')), 'zh-Hant': flatten(await loadCatalog('zh-Hant.js')) };
const [base, other] = [catalogs.en, catalogs['zh-Hant']];

for (const key of base.keys()) if (!other.has(key)) problems.push(`zh-Hant is missing ${key}`);
for (const key of other.keys()) if (!base.has(key)) problems.push(`en is missing ${key}`);
for (const [key, value] of base) {
  const a = placeholders(value);
  const b = placeholders(other.get(key));
  if (a && b && a.join() !== b.join()) problems.push(`${key}: placeholders differ (en {${a}} vs zh-Hant {${b}})`);
}

const files = (dir) => readdirSync(dir).flatMap((name) => {
  const path = join(dir, name);
  return statSync(path).isDirectory() ? files(path) : [path];
});
const KEY = /['"`]((?:kiosk|admin|common|time|greeting|errors|camera|reason|meta)\.[\w.]+)['"`]/g;
const ATTR = /data-i18n(?:-[\w-]+)?="(\w+\.[\w.]+)"/g; // real keys always contain a dot
let used = 0;
for (const file of files(web).filter((f) => /\.(html|js)$/.test(f) && !f.includes('/i18n/'))) {
  const text = readFileSync(file, 'utf8');
  for (const pattern of [KEY, ATTR]) {
    for (const [, key] of text.matchAll(pattern)) {
      used += 1;
      if (!base.has(key)) problems.push(`${relative(root, file)} uses unknown key ${key}`);
    }
  }
}

if (problems.length) {
  console.error(problems.join('\n'));
  process.exit(1);
}
console.log(`i18n OK: ${base.size} keys in en and zh-Hant, ${used} key references checked`);
