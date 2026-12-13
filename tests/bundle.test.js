import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('..', import.meta.url));
const BUNDLE_PATH = join(ROOT, 'scripts', 'app.bundle.js');

/** Símbolos exclusivos de cada um dos 7 módulos concatenados pelo build. */
const MODULE_MARKERS = [
  'function icon(',
  'function translateElement(',
  'ANONYMIZATION_TECHNIQUES',
  'function renderHeader(',
  'function renderCostAndRoi(',
  'function renderModal(',
  'function runSimScanAnimation(',
];

function runBuild(args) {
  return spawnSync(process.execPath, ['build.mjs', ...args], {
    cwd: ROOT,
    encoding: 'utf8',
  });
}

function withTempDir(callback) {
  const dir = mkdtempSync(join(tmpdir(), 'anonymize-bundle-'));
  try {
    return callback(dir);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

function normalizeEol(text) {
  return text.replace(/\r\n/g, '\n');
}

function sha256(text) {
  return createHash('sha256').update(text, 'utf8').digest('hex');
}

test('AC-01 gera bundle completo em caminho temporario sem import/export', () => {
  withTempDir((dir) => {
    const out = join(dir, 'bundle.js');
    const result = runBuild(['--out', out]);
    assert.equal(result.status, 0, `build falhou: ${result.stderr}`);

    const bundle = readFileSync(out, 'utf8');
    assert.ok(bundle.includes('(() => {'), 'wrapper IIFE ausente');
    assert.ok(bundle.length > 150000, `bundle pequeno demais: ${bundle.length} bytes`);
    for (const marker of MODULE_MARKERS) {
      assert.ok(bundle.includes(marker), `módulo ausente no bundle: ${marker}`);
    }
    assert.ok(!/^\s*(import|export)\s/m.test(bundle), 'sobrou import/export no bundle');
  });
});

test('AC-02 detecta drift entre o bundle versionado e os modulos', () => {
  withTempDir((dir) => {
    const out = join(dir, 'bundle.js');
    const result = runBuild(['--out', out]);
    assert.equal(result.status, 0, `build falhou: ${result.stderr}`);

    const fresh = sha256(normalizeEol(readFileSync(out, 'utf8')));
    const committed = sha256(normalizeEol(readFileSync(BUNDLE_PATH, 'utf8')));
    assert.equal(
      committed,
      fresh,
      'scripts/app.bundle.js desatualizado em relação aos módulos: rode `npm run build`',
    );
  });
});

test('AC-03 rejeita --out em diretorio inexistente sem arquivo parcial', () => {
  withTempDir((dir) => {
    const out = join(dir, 'ausente', 'bundle.js');
    const result = runBuild(['--out', out]);

    assert.notEqual(result.status, 0, 'build deveria falhar com diretório inexistente');
    assert.match(result.stderr, /diretório|diretorio|não existe|nao existe/i);
    assert.equal(existsSync(out), false, 'arquivo parcial foi criado');
  });
});

test('AC-04 sem --out mantem a saida padrao scripts/app.bundle.js', () => {
  const result = runBuild([]);
  assert.equal(result.status, 0, `build falhou: ${result.stderr}`);

  const bundle = readFileSync(BUNDLE_PATH, 'utf8');
  assert.ok(bundle.includes('(() => {'), 'bundle padrão não foi regravado');
  assert.ok(bundle.length > 150000, `bundle padrão pequeno demais: ${bundle.length} bytes`);
});
