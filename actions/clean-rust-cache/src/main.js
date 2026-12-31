import * as core from '@actions/core';
import { clean, prepare } from './lifecycle.js';
try {
  const key = core.getInput('cache-key', { required: true });
  const paths = core.getInput('cache-paths', { required: true });
  const plan = prepare({
    workspace: core.getInput('workspace') || '.',
    environment: core.getInput('environment') || 'host',
    cargoHome: core.getInput('cargo-home'),
    metadataHelper: core.getInput('metadata-helper'),
    kind: core.getInput('cache-kind', { required: true }),
    key,
    paths,
    pruneTarget: core.getBooleanInput('prune-target'),
  });
  const write = core.getInput('cache-write') || 'false';
  const hit = core.getInput('cache-hit') || 'false';
  const timing = core.getInput('timing') || 'post';
  if (![write, hit].every((value) => ['true', 'false'].includes(value)))
    throw new Error('cache-write and cache-hit must be true or false');
  if (!['inline', 'post'].includes(timing))
    throw new Error('Rust cleanup timing must be inline or post');
  if (timing === 'inline' && (plan.environment !== 'host' || plan.kind !== 'target'))
    throw new Error('Inline Rust cleanup requires a host target');
  if (timing === 'inline' || (write === 'true' && hit === 'false')) {
    plan.prunerCacheIdentity = core.getInput('pruner-cache-identity');
    if (plan.pruneTarget && !/^[a-f0-9]{64}$/.test(plan.prunerCacheIdentity))
      throw new Error('A graph-pruned target requires the pruner cache identity');
    if (timing === 'inline') {
      await clean(plan, { key, paths });
    } else {
      core.saveState('cleanup-plan', JSON.stringify(plan));
    }
  }
} catch (error) {
  core.setFailed(error);
}
