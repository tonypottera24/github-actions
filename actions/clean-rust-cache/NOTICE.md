# Rust cache cleanup source

The dependency cleanup algorithm is the unmodified `src/cleanup.ts` from
[Swatinem/rust-cache 2.9.3](https://github.com/Swatinem/rust-cache/tree/d1527c8f67ef9af357290475d4af4b0fab8f12e0).
Copyright Arpad Borsos and rust-cache contributors. Its license is in
[vendor/LICENSE](vendor/LICENSE); the original source identity is recorded in
[vendor/UPSTREAM.json](vendor/UPSTREAM.json).

This action owns the small metadata/configuration adapters and the public Action
lifecycle. The three local import adapters provide Cargo home, a filesystem
probe and the package input type. They do not replace the cleanup algorithm.
The published Action runs the committed bundle; it does not import a private
symbol from an upstream minified bundle. Runtime dependency notices are in
[THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt).

The existing cache actions retain restore, transport and save. Each cleanup
plan selects either Cargo downloads or compiled targets and is bound to that
group's key and ordered paths. The lifecycle calls the corresponding unmodified
upstream cleanup functions; it does not clean the other group.
This source integration composes the upstream cleanup with the existing native
cache identities and independent Cargo/target groups. A successful writer's
cleanup post runs before its earlier registered native cache-save post.

Cache restores preserve the dependency files in the archive. A successful
writer on a miss runs dependency-name cleanup before native saving. Same-name
old versions can remain. Registry cleanup can
remove sparse index config.json, so full offline use is not qualified.
No service retention, provider endpoint or protocol setting is changed.

Upgrade this source in this repository: verify the new upstream revision, review
cleanup changes, refresh the lock and provenance, rebuild, and run contract and
real Cargo/container qualification. CI verifies the source lock and rebuilt
bundle. Callers adopt an immutable action revision in one coordinated change.

Build with Node 24: `npm ci`, `npm run build`, `npm test`.
The permanent tests exercise files and Action interfaces with controlled Cargo
metadata. Real Cargo qualification belongs to the adoption evidence; those tests
do not claim hosted performance or real elapsed retention acceptance.
