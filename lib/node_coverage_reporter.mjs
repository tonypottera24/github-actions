// Consume the runner's own counters. In particular, unnamed callbacks count.
import { writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { Readable } from 'node:stream';
import { lcov, spec } from 'node:test/reporters';

async function* capture(events) {
  const output = process.env.NODE_COVERAGE_OUTPUT;
  for await (const event of events) {
    if (event.type === 'test:summary' && !event.data.file) {
      writeFileSync(join(output, 'tests.json'), JSON.stringify(event.data));
    }
    if (event.type === 'test:coverage') {
      writeFileSync(join(output, 'native.json'), JSON.stringify(event.data.summary));
      const stream = Readable.from([event]).compose(new lcov());
      writeFileSync(join(output, 'lcov.info'), (await stream.toArray()).join(''));
    }
    yield event;
  }
}

export default async function* reporter(events) {
  yield* Readable.from(capture(events)).compose(new spec());
}
