import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const action = fileURLToPath(new URL('../actions/check-node-quality/check.mjs', import.meta.url));

function fixture(t) {
  const checkout = mkdtempSync(join(tmpdir(), 'node-quality-'));
  t.after(() => rmSync(checkout, { recursive: true, force: true }));
  const project = join(checkout, 'site');
  mkdirSync(join(project, 'node_modules/.bin'), { recursive: true });
  const manifest = {
    name: 'node-quality-fixture',
    scripts: {
      'format:check': 'prettier --check .',
      lint: 'eslint . --max-warnings 0',
    },
    devDependencies: { prettier: '3.9.10', eslint: '10.17.0' },
  };
  const packages = { '': { devDependencies: manifest.devDependencies } };
  const json = (path, data) => writeFileSync(join(project, path), JSON.stringify(data));
  for (const [name, version] of Object.entries(manifest.devDependencies)) {
    const installed = `node_modules/${name}`;
    mkdirSync(join(project, installed));
    json(`${installed}/package.json`, { name, version });
    packages[installed] = { version };
    writeFileSync(
      join(project, 'node_modules/.bin', name),
      `#!/usr/bin/env node
console.log(${JSON.stringify(name)} + ' ' + process.argv.slice(2).join(' '));
process.exit(process.env.FAIL_TOOL === ${JSON.stringify(name)} ? 3 : 0);
`,
      { mode: 0o755 },
    );
  }
  const lock = { lockfileVersion: 3, packages };
  json('package.json', manifest);
  json('package-lock.json', lock);
  writeFileSync(join(project, '.nvmrc'), `${process.version}\n`);
  for (const config of ['eslint.config.js', '.prettierrc.mjs', '.prettierignore']) {
    writeFileSync(join(project, config), '');
  }
  const run = (overrides = {}) =>
    spawnSync(process.execPath, [action], {
      encoding: 'utf8',
      env: {
        ...process.env,
        GITHUB_WORKSPACE: checkout,
        QUALITY_DIRECTORY: 'site',
        ESLINT_CONFIG: 'eslint.config.js',
        PRETTIER_CONFIG: '.prettierrc.mjs',
        ...overrides,
      },
    });
  return { project, json, manifest, lock, run };
}

test('runs the two verified npm scripts from the caller directory', (t) => {
  const { run } = fixture(t);
  const result = run();
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stdout, /^prettier --check \.$/m);
  assert.match(result.stdout, /^eslint \. --max-warnings 0$/m);
});

test('fails unless the manifest, lockfile, and installed tools agree', (t) => {
  const { json, lock, run } = fixture(t);
  lock.packages['node_modules/eslint'].version = '10.14.0';
  json('package-lock.json', lock);
  const result = run();
  assert.equal(result.status, 1);
  assert.match(result.stderr, /eslint must match the exact version/);
  assert.equal(result.stdout, '');
});

test('rejects a lint script that does not treat warnings as failures', (t) => {
  const { json, manifest, run } = fixture(t);
  manifest.scripts.lint = 'eslint .';
  json('package.json', manifest);
  const result = run();
  assert.equal(result.status, 1);
  assert.match(result.stderr, /eslint \. --max-warnings 0/);
  assert.equal(result.stdout, '');
});

test('requires the selected runtime and project-owned configurations', (t) => {
  const { project, run } = fixture(t);
  const missing = run({ PRETTIER_CONFIG: '.prettierrc.json' });
  assert.equal(missing.status, 1);
  assert.match(missing.stderr, /\.prettierrc\.json/);
  writeFileSync(join(project, '.nvmrc'), '1.2.3\n');
  const wrongNode = run();
  assert.equal(wrongNode.status, 1);
  assert.match(wrongNode.stderr, /exact Node\.js version/);
});

test('rejects a project directory outside the checkout', (t) => {
  const result = fixture(t).run({ QUALITY_DIRECTORY: '..' });
  assert.equal(result.status, 1);
  assert.match(result.stderr, /outside the project/);
  assert.equal(result.stdout, '');
});

test('propagates an npm check failure', (t) => {
  const result = fixture(t).run({ FAIL_TOOL: 'eslint' });
  assert.equal(result.status, 3);
  assert.match(result.stdout, /^eslint \. --max-warnings 0$/m);
});
