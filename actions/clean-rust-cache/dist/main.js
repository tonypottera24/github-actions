// Includes rust-cache 2.9.3 (LGPL-3.0-only); see vendor/LICENSE and NOTICE.md.
import { g as getInput, a as getBooleanInput, s as saveState, b as setFailed } from './core-C-xz_ev7.js';
import { p as prepare, c as clean } from './lifecycle-Da4en-VR.js';
import 'os';
import 'crypto';
import 'fs';
import 'path';
import 'http';
import 'https';
import 'net';
import 'tls';
import 'events';
import 'assert';
import 'util';
import 'node:assert';
import 'node:net';
import 'node:http';
import 'node:stream';
import 'node:buffer';
import 'node:util';
import 'node:querystring';
import 'node:events';
import 'node:diagnostics_channel';
import 'node:tls';
import 'node:zlib';
import 'node:perf_hooks';
import 'node:util/types';
import 'node:worker_threads';
import 'node:url';
import 'node:async_hooks';
import 'node:console';
import 'node:dns';
import 'string_decoder';
import 'child_process';
import 'timers';
import 'node:child_process';
import 'node:fs/promises';
import 'node:os';
import 'node:path';

try {
    const key = getInput('cache-key', { required: true });
    const paths = getInput('cache-paths', { required: true });
    const plan = prepare({
        workspace: getInput('workspace') || '.',
        environment: getInput('environment') || 'host',
        cargoHome: getInput('cargo-home'),
        metadataHelper: getInput('metadata-helper'),
        kind: getInput('cache-kind', { required: true }),
        key,
        paths,
        pruneTarget: getBooleanInput('prune-target'),
    });
    const write = getInput('cache-write') || 'false';
    const hit = getInput('cache-hit') || 'false';
    const timing = getInput('timing') || 'post';
    if (![write, hit].every((value) => ['true', 'false'].includes(value)))
        throw new Error('cache-write and cache-hit must be true or false');
    if (!['inline', 'post'].includes(timing))
        throw new Error('Rust cleanup timing must be inline or post');
    if (timing === 'inline' && (plan.environment !== 'host' || plan.kind !== 'target'))
        throw new Error('Inline Rust cleanup requires a host target');
    if (timing === 'inline' || (write === 'true' && hit === 'false')) {
        plan.prunerCacheIdentity = getInput('pruner-cache-identity');
        if (plan.pruneTarget && !/^[a-f0-9]{64}$/.test(plan.prunerCacheIdentity))
            throw new Error('A graph-pruned target requires the pruner cache identity');
        if (timing === 'inline') {
            await clean(plan, { key, paths });
        }
        else {
            saveState('cleanup-plan', JSON.stringify(plan));
        }
    }
}
catch (error) {
    setFailed(error);
}
