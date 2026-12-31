import * as core from '@actions/core';
import { clean } from './lifecycle.js';
try {
  const value = core.getState('cleanup-plan');
  if (value) {
    const plan = JSON.parse(value);
    await clean(plan, { key: plan.key, paths: plan.paths.join('\n') });
  }
} catch (error) {
  core.setFailed(error);
}
