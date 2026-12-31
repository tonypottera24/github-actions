import { spawnSync } from 'node:child_process';
import { lstatSync, readFileSync, realpathSync } from 'node:fs';
import { isAbsolute, relative, resolve, sep } from 'node:path';

const version = /^(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)$/;
const commands = {
  'format:check': 'prettier --check .',
  lint: 'eslint . --max-warnings 0',
};

function isWithin(root, path) {
  const offset = relative(root, path);
  return offset !== '..' && !offset.startsWith(`..${sep}`) && !isAbsolute(offset);
}

function projectPath(root, name) {
  if (!name || isAbsolute(name)) {
    throw new Error('Project paths must be relative and stay within the workspace.');
  }
  const candidate = resolve(root, name);
  if (!isWithin(root, candidate)) {
    throw new Error(`Path resolves outside the project: ${name}`);
  }
  const path = realpathSync(candidate);
  if (!isWithin(root, path)) {
    throw new Error(`Path resolves outside the project: ${name}`);
  }
  return path;
}

function projectFile(root, name) {
  const path = projectPath(root, name);
  if (!lstatSync(resolve(root, name)).isFile()) {
    throw new Error(`Expected a regular project file: ${name}`);
  }
  return path;
}

function readJson(root, name) {
  return JSON.parse(readFileSync(projectFile(root, name), 'utf8'));
}

function verifyTools(root) {
  const selectedNode = readFileSync(projectFile(root, '.nvmrc'), 'utf8').trim().replace(/^v/, '');
  if (!version.test(selectedNode) || process.version !== `v${selectedNode}`) {
    throw new Error(
      `Run the exact Node.js version in .nvmrc before checking quality. Found ${process.version}.`,
    );
  }

  const manifest = readJson(root, 'package.json');
  const lock = readJson(root, 'package-lock.json');
  for (const [script, command] of Object.entries(commands)) {
    if (manifest.scripts?.[script] !== command) {
      throw new Error(`Expected the package.json script "${script}" to run "${command}".`);
    }
  }

  for (const tool of ['eslint', 'prettier']) {
    const selected = manifest.devDependencies?.[tool];
    if (typeof selected !== 'string' || !version.test(selected)) {
      throw new Error(`Pin an exact stable ${tool} version in package.json.`);
    }
    const installed = readJson(root, `node_modules/${tool}/package.json`);
    if (
      lock.packages?.['']?.devDependencies?.[tool] !== selected ||
      lock.packages?.[`node_modules/${tool}`]?.version !== selected ||
      installed.name !== tool ||
      installed.version !== selected
    ) {
      throw new Error(
        `${tool} must match the exact version in package.json, package-lock.json and node_modules. Run npm ci.`,
      );
    }
  }
}

function checkQuality() {
  const workspace = realpathSync(process.env.GITHUB_WORKSPACE);
  const root = projectPath(workspace, process.env.QUALITY_DIRECTORY);
  verifyTools(root);
  projectFile(root, process.env.ESLINT_CONFIG);
  projectFile(root, process.env.PRETTIER_CONFIG);
  projectFile(root, '.prettierignore');

  for (const script of Object.keys(commands)) {
    const result = spawnSync('npm', ['run', script], { cwd: root, stdio: 'inherit' });
    if (result.error) throw result.error;
    if (result.status !== 0) return result.status ?? 1;
  }
  return 0;
}

try {
  process.exitCode = checkQuality();
} catch (error) {
  console.error(`Node.js quality check failed: ${error.message.replace(/[\r\n]/g, ' ')}`);
  process.exitCode = 1;
}
