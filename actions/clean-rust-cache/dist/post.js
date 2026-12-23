// Includes rust-cache 2.9.3 (LGPL-3.0-only); see vendor/LICENSE and NOTICE.md.
import { c as getState, b as setFailed } from './core-C-xz_ev7.js';
import { c as clean } from './lifecycle-zVhc8esn.js';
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
    const value = getState('cleanup-plan');
    if (value) {
        const plan = JSON.parse(value);
        await clean(plan, { key: plan.key, paths: plan.paths.join('\n') });
    }
}
catch (error) {
    setFailed(error);
}
