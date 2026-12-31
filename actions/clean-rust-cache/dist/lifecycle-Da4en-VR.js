// Includes rust-cache 2.9.3 (LGPL-3.0-only); see vendor/LICENSE and NOTICE.md.
import { execFileSync } from 'node:child_process';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';

function requireValue(condition, message) {
    if (!condition)
        throw new Error(message);
}
function pathsOf(value) {
    return value
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean);
}
function expand(value) {
    return value.startsWith('~/') ? path.join(os.homedir(), value.slice(2)) : path.resolve(value);
}
function within(value, root) {
    const rel = path.relative(root, value);
    return rel === '' || (!rel.startsWith('..' + path.sep) && rel !== '..' && !path.isAbsolute(rel));
}
let nativeCargoHome;
async function nativeFor(plan) {
    requireValue(nativeCargoHome === undefined || nativeCargoHome === plan.cargoHome, 'One cleanup invocation must use one Cargo home');
    nativeCargoHome = plan.cargoHome;
    process.env.CARGO_HOME = plan.cargoHome;
    return await import('./cleanup-BpryQihz.js');
}
async function validateRoots(plan) {
    for (const p of [plan.workspace, plan.target, plan.cargoHome]) {
        try {
            requireValue((await fs.realpath(p)) === p, 'Cleanup root must not be a symlink');
        }
        catch (error) {
            if (error.code !== 'ENOENT')
                throw error;
        }
    }
}
function prepare({ workspace, environment, cargoHome, kind, key, paths, metadataHelper = '', pruneTarget = false, }) {
    const root = path.resolve(process.env.GITHUB_WORKSPACE);
    const resolved = path.resolve(root, workspace);
    requireValue(within(resolved, root), 'Rust cleanup workspace escapes GITHUB_WORKSPACE');
    requireValue(['host', 'ci-image'].includes(environment), 'Unsupported Rust cleanup environment');
    requireValue(environment === 'ci-image' ? path.isAbsolute(metadataHelper) : metadataHelper === '', 'Container cleanup requires an absolute Cargo metadata helper path');
    requireValue(['cargo', 'target'].includes(kind), 'Unsupported Rust cache kind');
    requireValue(typeof pruneTarget === 'boolean' &&
        (!pruneTarget || (kind === 'target' && environment === 'host')), 'cargo-autoprune requires a host target cache');
    const home = expand(cargoHome || process.env.CARGO_HOME || path.join(os.homedir(), '.cargo'));
    requireValue(home !== path.parse(home).root && home !== root, 'Invalid Cargo home');
    const target = path.join(resolved, 'target');
    const original = pathsOf(paths);
    const expanded = original.map(expand);
    const expected = kind === 'cargo' ? [path.join(home, 'registry'), path.join(home, 'git')] : [target];
    requireValue(JSON.stringify(expected) === JSON.stringify(expanded), 'Cleanup paths do not match the cache producer');
    requireValue(typeof key === 'string' && key.length > 0 && key.length <= 512 && !/[\r\n]/.test(key), 'Invalid cache key');
    return {
        version: 4,
        metadataHelper,
        pruneTarget,
        workspace: resolved,
        environment,
        cargoHome: home,
        target,
        kind,
        key,
        paths: original,
    };
}
async function pruneHostTarget(plan, env) {
    const version = '0.1.2';
    requireValue(/^[a-f0-9]{64}$/.test(plan.prunerCacheIdentity), 'Invalid pruner cache identity');
    const temp = await fs.realpath(process.env.RUNNER_TEMP);
    const directory = path.join(temp, 'cargo-autoprune-' + version, plan.prunerCacheIdentity);
    const binary = path.join(directory, 'cargo-autoprune');
    await fs.mkdir(directory, { recursive: true });
    requireValue((await fs.realpath(directory)) === directory, 'Pruner cache directory must not be a symlink');
    const cached = await fs.lstat(binary).catch((error) => {
        if (error.code !== 'ENOENT')
            throw error;
        return undefined;
    });
    if (cached) {
        requireValue(cached.isFile(), 'Pruner cache must contain a regular executable');
    }
    else {
        // Keep the tool build outside the target whose fingerprints it will inspect.
        const tool = await fs.mkdtemp(path.join(temp, 'build-cargo-autoprune-'));
        try {
            execFileSync('cargo', [
                'install',
                '--locked',
                '--version',
                '=' + version,
                '--root',
                tool,
                '--target-dir',
                path.join(tool, 'build'),
                'cargo-autoprune',
            ], {
                cwd: plan.workspace,
                env: { ...env, CARGO_ENCODED_RUSTFLAGS: '' },
                stdio: 'inherit',
            });
            await fs.rename(path.join(tool, 'bin', 'cargo-autoprune'), binary);
        }
        finally {
            await fs.rm(tool, { recursive: true, force: true });
        }
    }
    const installed = execFileSync(binary, ['--version'], {
        cwd: plan.workspace,
        env,
        encoding: 'utf8',
    }).trim();
    requireValue(installed === 'cargo-autoprune ' + version, 'Unexpected cargo-autoprune version');
    execFileSync(binary, ['autoprune', '--ci', plan.target], {
        cwd: plan.workspace,
        env,
        stdio: 'inherit',
    });
}
async function clean(plan, { key, paths }) {
    requireValue(plan &&
        typeof plan === 'object' &&
        Object.keys(plan).sort().join(',') ===
            'cargoHome,environment,key,kind,metadataHelper,paths,pruneTarget,prunerCacheIdentity,target,version,workspace', 'Invalid Rust cleanup plan');
    requireValue(plan.version === 4 &&
        plan.key === key &&
        JSON.stringify(plan.paths) === JSON.stringify(pathsOf(paths)), 'Rust cleanup plan differs from the producer key or ordered paths');
    const checked = prepare({
        workspace: plan.workspace,
        environment: plan.environment,
        cargoHome: plan.cargoHome,
        kind: plan.kind,
        key,
        paths,
        metadataHelper: plan.metadataHelper,
        pruneTarget: plan.pruneTarget,
    });
    requireValue(checked.target === plan.target && checked.workspace === plan.workspace, 'Invalid cleanup target');
    await validateRoots(plan);
    const env = { ...process.env, CARGO_HOME: plan.cargoHome };
    const args = ['metadata', '--all-features', '--locked', '--format-version', '1'];
    let stdout;
    if (plan.environment === 'host') {
        stdout = execFileSync('cargo', args, {
            cwd: plan.workspace,
            env: { ...env, CARGO_ENCODED_RUSTFLAGS: '' },
            encoding: 'utf8',
            maxBuffer: 32 * 1024 * 1024,
        });
    }
    else {
        stdout = execFileSync('python3', [plan.metadataHelper, 'metadata', plan.workspace], {
            cwd: plan.workspace,
            env,
            encoding: 'utf8',
            maxBuffer: 32 * 1024 * 1024,
        });
    }
    const metadata = JSON.parse(stdout);
    requireValue(Array.isArray(metadata.packages) &&
        metadata.packages.length > 0 &&
        Array.isArray(metadata.workspace_members) &&
        metadata.workspace_members.length > 0, 'Cargo metadata did not return a workspace; refuse cleanup');
    const kinds = new Set(['lib', 'cdylib', 'dylib', 'rlib', 'staticlib', 'proc-macro']);
    const packages = metadata.packages
        .filter((p) => !within(path.dirname(p.manifest_path), plan.workspace))
        .map((p) => ({
        name: p.name,
        version: p.version,
        path: path.dirname(p.manifest_path),
        targets: p.targets.filter((t) => t.kind.some((k) => kinds.has(k))).map((t) => t.name),
    }));
    const native = await nativeFor(plan);
    if (plan.kind === 'target') {
        // Use the workspace fingerprints while they still exist, before dependency-only cleanup.
        if (plan.pruneTarget)
            await pruneHostTarget(plan, env);
        try {
            await native.cleanTargetDir(plan.target, packages);
        }
        catch (error) {
            if (error.code !== 'ENOENT')
                throw error;
        }
    }
    // Empty optional Cargo directories have no contents to clean.
    if (plan.kind === 'cargo') {
        for (const directory of ['registry/index', 'registry/src', 'registry/cache'])
            await fs.mkdir(path.join(plan.cargoHome, directory), { recursive: true });
        await native.cleanRegistry(packages, true);
        await native.cleanGit(packages);
    }
    console.log('Prepared Rust dependency cache: ' +
        JSON.stringify({
            environment: plan.environment,
            workspace: plan.workspace,
            dependencies: packages.length,
            key: plan.key,
        }));
}

export { clean as c, prepare as p };
