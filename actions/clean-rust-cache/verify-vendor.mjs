import fs from 'node:fs';
import { createHash } from 'node:crypto';
const provenance = JSON.parse(fs.readFileSync('vendor/UPSTREAM.json', 'utf8'));
const actual = createHash('sha256').update(fs.readFileSync('vendor/cleanup.ts')).digest('hex');
if (actual !== provenance.sha256)
  throw new Error('Vendored cleanup differs from its selected upstream source lock');
for (const directory of ['dist', '.build']) fs.rmSync(directory, { recursive: true, force: true });
