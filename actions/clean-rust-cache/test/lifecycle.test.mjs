import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';

const action = fileURLToPath(new URL('..', import.meta.url));
function output(file, name) {
  const lines = fs.readFileSync(file, 'utf8').split('\n');
  const start = lines.findIndex((s) => s.startsWith(name + '<<'));
  if (start < 0) return '';
  const end = lines.indexOf(lines[start].slice(name.length + 2), start + 1);
  return lines.slice(start + 1, end).join('\n');
}
function fixture(t, kind = 'target') {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'rust-cache-contract-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const workspace = path.join(root, 'workspace'),
    home = path.join(root, 'cargo');
  const write = (name, value = 'compiled') => {
    const p = path.join(root, name);
    fs.mkdirSync(path.dirname(p), { recursive: true });
    fs.writeFileSync(p, value);
    return p;
  };
  const needed = write('workspace/target/debug/deps/libneeded-current.rlib');
  const variant = write('workspace/target/debug/deps/libneeded-older.rlib');
  const obsolete = write('workspace/target/debug/deps/libremoved-old.rlib');
  write('workspace/target/debug/build/needed-current/output');
  write('workspace/target/debug/.fingerprint/needed-current/lib-needed');
  write('cargo/registry/cache/registry/needed-1.0.0.crate');
  const oldArchive = write('cargo/registry/cache/registry/removed-1.0.0.crate');
  write('cargo/registry/src/registry/needed-1.0.0/lib.rs');
  write('cargo/registry/index/registry/config.json', '{}');
  const metadata = {
    workspace_members: ['workspace'],
    packages: [
      {
        name: 'workspace',
        version: '1.0.0',
        manifest_path: workspace + '/Cargo.toml',
        targets: [{ name: 'workspace', kind: ['bin'] }],
      },
      {
        name: 'needed',
        version: '1.0.0',
        manifest_path: root + '/dependency/Cargo.toml',
        targets: [{ name: 'needed', kind: ['lib'] }],
      },
    ],
  };
  const executable = write(
    'bin/cargo',
    '#!' +
      process.execPath +
      '\n' +
      'const fs=require("node:fs"); fs.writeFileSync(process.env.METADATA_CALL,JSON.stringify({args:process.argv.slice(2),cwd:process.cwd()})); ' +
      'if(process.env.FAIL_METADATA)process.exit(1); console.log(' +
      JSON.stringify(JSON.stringify(metadata)) +
      ');\n',
  );
  fs.chmodSync(executable, 0o755);
  const python = write(
    'bin/python3',
    '#!' +
      process.execPath +
      '\n' +
      'require("node:fs").writeFileSync(process.env.METADATA_CALL,JSON.stringify({args:process.argv.slice(2),cwd:process.cwd(),encoded:process.env.CARGO_ENCODED_RUSTFLAGS})); console.log(' +
      JSON.stringify(JSON.stringify(metadata)) +
      ');\n',
  );
  fs.chmodSync(python, 0o755);
  const key = 'rust-compatible-key',
    paths = kind === 'cargo' ? home + '/registry\n' + home + '/git' : workspace + '/target';
  const env = {
    ...process.env,
    PATH: root + '/bin:' + process.env.PATH,
    GITHUB_WORKSPACE: root,
    GITHUB_OUTPUT: write('outputs', ''),
    GITHUB_STATE: write('state', ''),
    METADATA_CALL: root + '/metadata-call',
    RUNNER_TEMP: root,
    'INPUT_PRUNE-TARGET': 'false',
    INPUT_WORKSPACE: workspace,
    INPUT_ENVIRONMENT: 'host',
    'INPUT_CARGO-HOME': home,
    'INPUT_CACHE-KEY': key,
    'INPUT_CACHE-PATHS': paths,
    'INPUT_CACHE-WRITE': 'false',
    'INPUT_CACHE-KIND': kind,
  };
  function run(file = 'main.js', values = {}) {
    const result = spawnSync(process.execPath, [path.join(action, 'dist', file)], {
      env: { ...env, ...values },
      encoding: 'utf8',
    });
    return result;
  }
  return { root, workspace, home, key, paths, needed, variant, obsolete, oldArchive, env, run };
}

test('successful writer post uses upstream cleanup and retains current dependency variants', (t) => {
  for (const kind of ['cargo', 'target']) {
    const f = fixture(t, kind);
    assert.equal(
      f.run('main.js', { HOME: f.root, 'INPUT_CARGO-HOME': '~/cargo', 'INPUT_CACHE-WRITE': 'true' })
        .status,
      0,
    );
    const plan = output(f.env.GITHUB_STATE, 'cleanup-plan');
    assert.equal(JSON.parse(plan).key, f.key);
    assert.deepEqual(JSON.parse(plan).paths, f.paths.split('\n'));
    assert.equal(output(f.env.GITHUB_STATE, 'cleanup-plan'), plan);
    assert.equal(f.run('post.js', { 'STATE_cleanup-plan': plan }).status, 0);
    assert.ok(fs.existsSync(f.needed) && fs.existsSync(f.variant));
    assert.equal(fs.existsSync(f.obsolete), kind === 'cargo');
    assert.equal(fs.existsSync(f.oldArchive), kind === 'target');
    assert.ok(fs.existsSync(f.home + '/registry/cache/registry/needed-1.0.0.crate'));
    assert.deepEqual(JSON.parse(fs.readFileSync(f.env.METADATA_CALL)), {
      args: ['metadata', '--all-features', '--locked', '--format-version', '1'],
      cwd: f.workspace,
    });
  }
});

test('host target cleanup runs the pinned pruner before workspace artifacts are removed', (t) => {
  for (const [timing, cached, prunerExit] of [
    ['post', false, 0],
    ['post', true, 0],
    ['post', false, 1],
    ['post', true, 1],
    ['inline', false, 0],
    ['inline', true, 0],
    ['inline', true, 1],
  ]) {
    const f = fixture(t);
    const identity = '1'.repeat(64);
    const tool = path.join(f.root, 'cargo-autoprune-0.1.2', identity, 'cargo-autoprune');
    const installCall = path.join(f.root, 'install-call');
    const binary = path.join(f.workspace, 'target/debug/app');
    fs.writeFileSync(binary, 'workspace binary');
    const cargo = path.join(f.root, 'bin/cargo');
    fs.renameSync(cargo, cargo + '-metadata');
    fs.writeFileSync(
      cargo,
      `#!/bin/sh
set -eu
if [ "$1" = install ]; then
  test "$2 $3 $4" = '--locked --version =0.1.2'
  test "$5" = --root
  test "$7" = --target-dir
  test "$8" = "$6/build"
  test "$9" = cargo-autoprune
  touch "$RUNNER_TEMP/install-call"
  mkdir -p "$6/bin"
  cp "$RUNNER_TEMP/test-pruner" "$6/bin/cargo-autoprune"
else
  exec "$RUNNER_TEMP/bin/cargo-metadata" "$@"
fi
`,
      { mode: 0o755 },
    );
    fs.writeFileSync(
      path.join(f.root, 'test-pruner'),
      `#!/bin/sh
set -eu
if [ "$1" = --version ]; then
  echo 'cargo-autoprune 0.1.2'
  exit 0
fi
test "$1 $2" = 'autoprune --ci'
test "$3" = "$PWD/target"
test -f "$3/debug/app"
exit ${prunerExit}
`,
      { mode: 0o755 },
    );
    if (cached) {
      fs.mkdirSync(path.dirname(tool), { recursive: true });
      fs.copyFileSync(path.join(f.root, 'test-pruner'), tool);
    }
    const main = f.run('main.js', {
      INPUT_TIMING: timing,
      'INPUT_CACHE-WRITE': String(timing === 'post'),
      'INPUT_PRUNE-TARGET': 'true',
      'INPUT_PRUNER-CACHE-IDENTITY': identity,
    });
    const plan = output(f.env.GITHUB_STATE, 'cleanup-plan');
    if (timing === 'post') {
      assert.equal(main.status, 0, main.stderr + main.stdout);
      const post = f.run('post.js', { 'STATE_cleanup-plan': plan });
      assert.equal(post.status, prunerExit, post.stderr + post.stdout);
    } else {
      assert.equal(main.status, prunerExit, main.stderr + main.stdout);
      assert.equal(plan, '');
    }
    assert.equal(fs.existsSync(installCall), !cached);
    assert.ok(fs.statSync(tool).isFile());
    assert.ok(!fs.readdirSync(f.root).some((name) => name.startsWith('build-cargo-autoprune-')));
    assert.equal(fs.existsSync(binary), prunerExit !== 0);
    assert.ok(fs.existsSync(f.needed));
  }
});

test('read-only consumers do not register native save cleanup', (t) => {
  const f = fixture(t);
  assert.equal(f.run().status, 0);
  assert.equal(output(f.env.GITHUB_STATE, 'cleanup-plan'), '');
  assert.equal(f.run('post.js').status, 0);
  assert.ok(fs.existsSync(f.obsolete));
});

test('cache setup preserves older artifacts and schedules cleanup only for a writer miss', (t) => {
  for (const [prune, write, hit] of [
    [false, true, false],
    [false, true, true],
    [false, false, false],
    [true, true, false],
    [true, false, false],
    [true, true, true],
  ]) {
    const f = fixture(t);
    const old = new Date(Date.now() - 8 * 24 * 60 * 60 * 1000);
    fs.utimesSync(f.needed, old, old);
    assert.equal(
      f.run('main.js', {
        'INPUT_CACHE-HIT': String(hit),
        'INPUT_CACHE-WRITE': String(write),
        'INPUT_PRUNE-TARGET': String(prune),
        'INPUT_PRUNER-CACHE-IDENTITY': prune && write && !hit ? '1'.repeat(64) : '',
      }).status,
      0,
    );
    assert.ok(fs.existsSync(f.needed));
    assert.ok(fs.existsSync(f.variant));
    assert.equal(Boolean(output(f.env.GITHUB_STATE, 'cleanup-plan')), write && !hit);
  }
});

test('invalid keys, paths and escaped workspaces reject registration before touching dependencies', (t) => {
  const f = fixture(t);
  for (const values of [
    { 'INPUT_CACHE-KEY': 'bad\nkey' },
    { 'INPUT_CACHE-PATHS': f.paths + '\n' + f.home + '/other' },
    { INPUT_WORKSPACE: path.dirname(f.root) },
  ]) {
    const result = f.run('main.js', values);
    assert.notEqual(result.status, 0);
    assert.ok(fs.existsSync(f.obsolete) && fs.existsSync(f.needed));
  }
});

test('metadata failure stops before any cleanup', (t) => {
  const f = fixture(t);
  assert.equal(f.run('main.js', { 'INPUT_CACHE-WRITE': 'true' }).status, 0);
  const plan = output(f.env.GITHUB_STATE, 'cleanup-plan');
  assert.notEqual(f.run('post.js', { 'STATE_cleanup-plan': plan, FAIL_METADATA: '1' }).status, 0);
  assert.ok(fs.existsSync(f.obsolete) && fs.existsSync(f.oldArchive));
});

test('container metadata uses the existing verified CI image execution interface', (t) => {
  const f = fixture(t);
  assert.notEqual(
    f.run('main.js', { INPUT_ENVIRONMENT: 'ci-image', 'INPUT_CACHE-WRITE': 'true' }).status,
    0,
  );
  const helper = path.join(f.root, 'metadata.py');
  assert.equal(
    f.run('main.js', {
      INPUT_ENVIRONMENT: 'ci-image',
      'INPUT_CACHE-WRITE': 'true',
      'INPUT_METADATA-HELPER': helper,
    }).status,
    0,
  );
  const plan = output(f.env.GITHUB_STATE, 'cleanup-plan');
  const encoded = '--cfg\u001fcache_fixture';
  const result = f.run('post.js', { 'STATE_cleanup-plan': plan, CARGO_ENCODED_RUSTFLAGS: encoded });
  assert.equal(result.status, 0, result.stderr + result.stdout);
  const call = JSON.parse(fs.readFileSync(f.env.METADATA_CALL));
  assert.deepEqual(call.args, [helper, 'metadata', f.workspace]);
  assert.equal(call.cwd, f.workspace);
  assert.equal(call.encoded, encoded);
  assert.ok(!fs.existsSync(f.obsolete));
});
