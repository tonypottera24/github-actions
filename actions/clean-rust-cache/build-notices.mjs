import fs from 'node:fs';
import path from 'node:path';
const lock = JSON.parse(fs.readFileSync('package-lock.json', 'utf8'));
let text =
  'Runtime packages distributed in the Action bundle.\nUpstream Rust cleanup: see vendor/LICENSE and NOTICE.md.\n';
for (const [directory, entry] of Object.entries(lock.packages)) {
  if (!directory || entry.dev) continue;
  const license = fs
    .readdirSync(directory)
    .find((name) => /^licen[cs]e(?:\.[a-z]+|-mit)?$/i.test(name));
  if (!license) throw new Error('Missing license for ' + directory);
  text +=
    '\n===== ' +
    directory.replace('node_modules/', '') +
    '@' +
    entry.version +
    ' =====\n' +
    fs.readFileSync(path.join(directory, license), 'utf8') +
    '\n';
}
fs.writeFileSync('THIRD_PARTY_NOTICES.txt', text);
