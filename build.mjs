// @ts-check
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';

const DEFAULT_OUT = 'scripts/app.bundle.js';

const files = [
  'scripts/icons.js',
  'scripts/i18n.js',
  'scripts/data.js',
  'scripts/sections.js',
  'scripts/areas.js',
  'scripts/modals.js',
  'scripts/main.js',
];

/**
 * Resolve o caminho de saída a partir dos argumentos da CLI.
 * @param {string[]} argv
 * @returns {string}
 */
function resolveOutPath(argv) {
  const index = argv.indexOf('--out');
  if (index === -1) {
    return DEFAULT_OUT;
  }
  const value = argv[index + 1];
  if (!value || value.startsWith('--')) {
    throw new Error('Uso: node build.mjs [--out <arquivo>]');
  }
  return value;
}

const parts = files.map((file) => {
  const raw = readFileSync(file, 'utf8');
  return raw
    .replace(/^\s*import\s+[\s\S]*?from\s+['"][^'"]+['"];?\s*$/gm, '')
    .replace(/^\s*export\s+/gm, '');
});

const bundle = `// Generated from modular scripts/ (icons.js, i18n.js, data.js, sections.js, areas.js, modals.js, main.js)\n(() => {\n'use strict';\n${parts.join('\n\n')}\n})();\n`;

let outPath = DEFAULT_OUT;
try {
  outPath = resolveOutPath(process.argv.slice(2));
} catch (error) {
  console.error(`Erro: ${/** @type {Error} */ (error).message}`);
  process.exit(1);
}

const targetDir = dirname(resolve(outPath));
if (!existsSync(targetDir)) {
  console.error(`Erro: diretório de saída não existe: ${targetDir}`);
  process.exit(1);
}

writeFileSync(outPath, bundle, 'utf8');
// Saída padrão do CLI de build (o bundle é consumido por scripts, não por logs).
process.stdout.write(`Bundle gerado com sucesso: ${outPath} (${bundle.length} bytes)\n`);
