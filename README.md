# GitHub Actions

Use `setup-*` actions to prepare tools and `check-*-quality` actions to check
formatting and lint. Coverage actions run instrumented tests, merge measurements,
or report existing results according to the verb in their name.

## Reclaim runner disk space

Use `actions/reclaim-runner-disk` on a disposable Ubuntu runner with
noninteractive sudo. It removes the preinstalled .NET, Android SDK and Haskell
toolchains. Call it before setup in jobs that can run without those toolchains.
The action logs allocated bytes by toolchain and available root filesystem
bytes before and after cleanup.

```yaml
- uses: tonypottera24/github-actions/actions/reclaim-runner-disk@FULL_COMMIT_SHA
```

## Check Go quality, measure tests and report coverage

Use the project's Go toolchain with Bash and Python 3. Select one module per
invocation with `directory` (the checkout root by default). The quality action
lists files that need `gofmt`, checks `go mod tidy -diff` and runs `go vet ./...`.
Formatting includes platform-specific sources and skips vendored dependencies
and directories with their own `go.mod`. Use Go 1.23 or later for `tidy -diff`.

```yaml
- uses: actions/setup-go@d8cbb8045d7f43706b9177cceb36c1f91a6644d5 # v7.1.0
  with:
    go-version-file: go.mod
- uses: tonypottera24/github-actions/actions/check-go-quality@FULL_COMMIT_SHA
- uses: tonypottera24/github-actions/actions/run-go-coverage@FULL_COMMIT_SHA
  id: go-tests
  with:
    race: 'true'
- uses: tonypottera24/github-actions/actions/report-go-coverage@FULL_COMMIT_SHA
  with:
    profile: ${{ steps.go-tests.outputs.profile }}
    minimum: '85'
```

`run-go-coverage` runs `go test -count=1 -v ./...` with a fresh profile.
Set `race` to enable the race detector on a supported runner. Tests inherit
the caller's environment. The `profile` output points to the raw profile in
the runner's temporary directory and is available only after tests pass.

Pass the profile to `report-go-coverage` in the same job. For a module below
the checkout root, select the same `directory` in both steps. The reporter
can also read an existing profile relative to the module. It uses the
module's sources and `go tool cover -func` to calculate the total statement
coverage. The job summary and `coverage` output show the percentage rounded
to one decimal place. Code executed only in separately built processes is
outside this measurement.

The optional `minimum` is compared with that displayed total. A lower result
fails the report step after writing the summary and output.

## Set up Node.js

Use `actions/setup-node` after checkout. Pass the project's Node.js version file
and npm lockfile as paths relative to the checkout. The action installs Node.js
and restores npm downloads. Run `npm ci` in the application directory.

```yaml
- name: Set up Node.js
  uses: tonypottera24/github-actions/actions/setup-node@FULL_COMMIT_SHA
  with:
    node-version-file: .nvmrc
    cache-dependency-path: package-lock.json
- run: npm ci
```

## Check Node.js quality

Use `actions/check-node-quality` after installing the project's Node.js version
and running `npm ci`. Declare an exact Node.js version in `.nvmrc` and exact
stable ESLint and Prettier development dependencies in `package.json`. The
action checks the installed versions against the manifest and npm lockfile, then
runs both project scripts:

| Script | Command |
| --- | --- |
| `format:check` | `prettier --check .` |
| `lint` | `eslint . --max-warnings 0` |

Keep the settings and `.prettierignore` in the project directory. The default
config paths are `eslint.config.mjs` and `.prettierrc.json`. Pass the project's
paths when it uses different filenames.

```yaml
- uses: tonypottera24/github-actions/actions/check-node-quality@FULL_COMMIT_SHA
  with:
    directory: site
    eslint-config: eslint.config.js
    prettier-config: .prettierrc.mjs
```

From the repository root, use the Node.js version in `.nvmrc` and run
`npm ci`, `npm run format:check` and `npm run lint`. This checks the JavaScript
sources and tests. Build the cache cleanup action in `actions/clean-rust-cache`
with its own lockfile and the Node.js 24 runtime used by the action.

## Set up Python and uv

Use `actions/setup-python` after checkout. Choose one Python version with
`python-version` (including a matrix value) or `python-version-file` relative
to the checkout. The action passes the resolved version to setup-uv, requires
a verified checksum for the exact uv release (default `0.11.15`), and scopes
the download cache to that release and the job's lockfiles.

```yaml
- name: Set up Python and uv
  id: python
  uses: tonypottera24/github-actions/actions/setup-python@FULL_COMMIT_SHA
  with:
    python-version: '3.12'
    cache-lockfiles: requirements-lint.txt
- name: Install locked tools
  env:
    UV_PYTHON: ${{ steps.python.outputs.python-path }}
  run: |
    uv venv --no-python-downloads .venv
    uv pip sync --python .venv/bin/python --require-hashes requirements-lint.txt
```

The caller creates or syncs its environment, chooses dependency groups and
runs checks. For a uv project, pass `uv.lock` and run `uv sync --locked` with
the same `UV_PYTHON` binding. Set `working-directory` for a subproject and
use that directory in the install step too. Supply each cache input on a
separate line relative to that directory. Use `enable-cache: 'false'` to
omit the cache and its lockfile list.

For mixed toolchains, `update-environment: 'false'` leaves the Python build
environment unchanged. Set `UV_NO_MODIFY_PATH: '1'` on the setup step to
keep uv off PATH too. Use the `python-path` and `uv-path` outputs to invoke
the tools explicitly. The action also exposes `python-version`, `uv-version`,
`cache-key` and `cache-hit`. Use `uv-version` to select another exact release
supported by the pinned setup-uv checksum list.

## Check Python quality

Install the project's locked development tools with uv before using
`actions/check-python-quality`. The action uses Python 3 and the prepared Ruff
executable to run `ruff format --check` and `ruff check` with the project's
configuration and exclusions. Paths in `targets` and `ruff-executable` are
relative to the project directory.

```yaml
- uses: tonypottera24/github-actions/actions/check-python-quality@FULL_COMMIT_SHA
  with:
    directory: services/api
    ruff-executable: .venv/bin/ruff
    targets: '["src", "tests"]'
```

The defaults check the entire project with `ruff` on `PATH`.

## Run and report Python coverage

Install coverage.py in the project's locked Python environment. For a uv
project, use `uv sync --locked` with the appropriate dependency groups. For
hash-locked requirements, include coverage.py in the same `uv pip sync`
as the test dependencies. This repository tests with coverage.py 7.16.2.

```yaml
- name: Measure Python tests
  id: measured
  uses: tonypottera24/github-actions/actions/run-python-coverage@FULL_COMMIT_SHA
  with:
    arguments: '["discover", "-s", "tests", "-v"]'
- name: Report Python coverage
  uses: tonypottera24/github-actions/actions/report-python-coverage@FULL_COMMIT_SHA
  with:
    data-file: ${{ steps.measured.outputs.data-file }}
```

Both actions accept `directory` (default `.`) and `python` (default
`.venv/bin/python`) relative to the checkout. Set source paths, omissions,
report precision and any `fail_under` threshold in the project's coverage.py
configuration.

The run action executes one suite under `coverage run --branch`. It passes
the JSON arguments directly to `unittest` or, with `module: pytest`, to
pytest. For another sequential suite in the same job, pass the first
`data-file` output as `append-to`. Independent calls start with fresh data.

The report action appends Markdown to the job summary and returns the
coverage.py exit status, including threshold failures. It reads only the
selected database. For suites already measured with pytest-cov or parallel
workers, keep test selection and combination in the project and pass the
combined file relative to `directory`. Run each test suite once.

## Set up Rust

Use `actions/setup-rust` after checking out the caller repository on a runner
with rustup. The action selects the Rust toolchain declared in
`rust-toolchain.toml` and caches Cargo registry downloads using the toolchain
file and `Cargo.lock`. The caller runs the build or tests and configures any
private dependency access.

Replace `FULL_COMMIT_SHA` with a full commit SHA from this repository.

```yaml
- name: Set up Rust
  uses: tonypottera24/github-actions/actions/setup-rust@FULL_COMMIT_SHA
- name: Run tests
  run: cargo test --locked
```

Set the `workspace` input to a path relative to the checkout when the Rust
workspace is in a subdirectory. The default is the checkout root. Run Cargo
from that workspace so rustup selects the same toolchain.

Cargo downloads and compiled dependencies have independent native cache keys.
The download key follows the locked external dependencies and Cargo source
configuration. The compiled key also includes the workspace manifests, pinned
toolchain, runner and compiler identity. A successful writer cleans each new
archive before GitHub saves it.

Set `cache-write: 'false'` in a workflow that should only read caches. A job
dedicated to warming caches can set `cache-maintenance: 'true'` and use
`cargo-cache-hit` and `target-cache-hit` to select the preparation it needs.
Use the same `cache-key` namespace for readers and writers of the same build
configuration.

Workflows that prepare Rust inside a CI image can call `actions/rust-cache`
with the image's compiler identity, workspace and Cargo home. This is the same
cache implementation used by `actions/setup-rust`.

## Check Rust quality

Use `actions/check-rust-quality` after setting up the project's pinned Rust
toolchain with the `clippy` and `rustfmt` components on a runner with Python 3.
The default checks workspace formatting and runs Clippy on all workspace
targets with `--locked` and `-D warnings`.

```yaml
- uses: tonypottera24/github-actions/actions/check-rust-quality@FULL_COMMIT_SHA
  with:
    directory: crates/service
    format-all: 'false'
    clippy-arguments: '["--all-targets", "--all-features"]'
```

Use `checks: format` or `checks: lint` when an existing workflow runs the two
checks in separate steps. Pass Cargo package, target, and feature selectors
as a JSON array in `clippy-arguments`.

## Set up Rust coverage

Use `actions/setup-rust-coverage` on a Linux x86-64 runner with Python 3 and
rustup. The action adds `llvm-tools-preview` to the workspace's active toolchain,
checks the release archive's SHA-256, and puts the verified
`cargo-llvm-cov 0.9.1` on `PATH`. Use the same workspace for Rust setup and
coverage.

```yaml
- name: Set up Rust
  uses: tonypottera24/github-actions/actions/setup-rust@FULL_COMMIT_SHA
- name: Set up Rust coverage
  uses: tonypottera24/github-actions/actions/setup-rust-coverage@FULL_COMMIT_SHA
- name: Measure test coverage
  run: cargo llvm-cov --locked
```

## Set up Terraform

Use `actions/setup-terraform` after checking out the caller repository on a
Linux x86-64 runner with Python 3. It verifies the Terraform release selected by
the caller's exact version file. It caches provider downloads against the
caller's lockfiles and exports `TF_PLUGIN_CACHE_DIR`.

```yaml
- uses: tonypottera24/github-actions/actions/setup-terraform@FULL_COMMIT_SHA
  with:
    version-file: .terraform-version
    cache-lockfiles: '**/.terraform.lock.hcl'
```

For jobs that initialize different Terraform roots, set `cache-scope` and
`cache-lockfiles` to identify the provider set that the job actually uses.

## Check Terraform quality

Use `actions/check-terraform-quality` after setup. The default checks the
checkout as one root. It runs `terraform fmt -check -recursive` once, then
`init -backend=false -lockfile=readonly`, `validate` and `test` for each root.
For multiple roots, list them as a JSON array. Paths are relative to
`directory`, which defaults to the checkout. Use `skip-tests` for roots
that only need initialization and validation.

```yaml
- uses: tonypottera24/github-actions/actions/check-terraform-quality@FULL_COMMIT_SHA
  with:
    roots: '["bootstrap", "services", "examples"]'
    skip-tests: '["examples"]'
```

Each root uses a separate temporary Terraform data directory and shares the
provider cache from setup. A failed phase skips dependent work in that root.
The action checks the remaining roots, reports timings and fails the job.
Set `root-timeout-seconds` to limit each root's combined phases. Without it,
the job timeout applies. For a cache preparation job, `mode: warm-cache` runs
only the locked initialization for each root.

Use mock providers for credential-free checks. Terraform tests execute the
caller's test files, which can provision resources if written to do so.
Keep credentials and deployment steps in separate jobs.

## Run Rust coverage

With Rust and cargo-llvm-cov installed, run the locked test suite once.
Pass the measurement to a required report step at the same approved commit.

```yaml
- id: rust-tests
  uses: tonypottera24/github-actions/actions/run-rust-coverage@FULL_COMMIT_SHA
  with:
    arguments: '["--workspace", "--all-targets"]'

- uses: tonypottera24/github-actions/actions/report-rust-coverage@FULL_COMMIT_SHA
  with:
    measurement: ${{ steps.rust-tests.outputs.measurement }}
    min-lines: '80'
```

Set `workspace` for a nested Cargo workspace. The runner clears old profiles,
runs the tests with `--no-report`, and captures LLVM JSON under
`target/rust-coverage/`. Use `clean: all` for cached binaries whose old
coverage mappings could affect the result. Keep optional HTML exports,
artifact uploads and project-specific test orchestration in the workflow.

## Merge LLVM coverage

Use `actions/merge-llvm-coverage` after collecting the profiles and instrumented
objects for one report. Supply a checkout-relative JSON manifest with
`version: 1` and two maps, `profiles` and `objects`. Each map uses paths relative
to the checkout as keys and the expected lowercase SHA-256 digest as its value.
Profiles can be LLVM raw profiles or indexed profiles. Objects can be
instrumented executables or coverage mapping objects.

```yaml
- uses: tonypottera24/github-actions/actions/merge-llvm-coverage@FULL_COMMIT_SHA
  with:
    manifest: coverage-inputs.json
    llvm-bin: ${{ steps.toolchain.outputs.llvm-bin }}
    output-directory: merged-coverage
```

Build the manifest from the expected artifacts for the selected test run and
verify their build identity in the calling workflow. Supply the LLVM tools
matching that build. The Action verifies every declared digest, merges the
profiles with `llvm-profdata`, and uses `llvm-cov` to write `coverage.profdata`,
`summary.json`, `coverage.txt`, and `html/index.html` in the new directory. The
caller selects the test groups and evaluates the coverage gates.
Set `export-reports: 'false'` when the caller already has a reporting step and
only needs the verified, merged profile.

## Report Rust coverage

`actions/report-rust-coverage` accepts the run action's `measurement` or
the merge action's `summary` directly. Supply `min-lines` and/or
`min-functions` as percentages. Omit both to report without a floor.
The default scope is LLVM's totals. Set `source` to count one source file
by relative path. Missing or ambiguous matches fail the check.

For a suite with several stages, supply a checkout-relative `policy` and a
`measurement` file. Both use version 1 and the same `suite`. Measurements
identify the checked-out Git `revision` and map stage names under `files`
to lists of records containing `path`, `lines` and `functions`. Each metric
contains integer `count` and `covered` counters. Each entry in the policy's
`gates` list specifies `name`, `stage`, file `patterns` and optional
`min_lines` and `min_functions`. Include a gate for each measured stage.

The report step evaluates counters before rounding, writes
`coverage/summary.json` and `coverage/summary.md` from the checkout root,
appends Markdown to the job summary, then fails for missed thresholds.
Use `scope-note` for context. Keep the required report step under the same
condition as its measurement and retain artifacts on a failed gate.

## Run and report Node.js coverage

Use Node.js 26.7 or later with native test coverage, Python 3.12+ and a Git
checkout. Install locked dependencies and build any test inputs first.
The run action checks the selected runtime against the project's exact
`.nvmrc` when present. It invokes `node --test` once, including files the tests
never load. The report action checks the measured revision, source inventory,
passing test count and line and function thresholds. It writes the job summary
before returning a failing result for missed thresholds.

```yaml
- uses: tonypottera24/github-actions/actions/run-node-coverage@FULL_COMMIT_SHA
  id: tests
  with:
    directory: site
- uses: tonypottera24/github-actions/actions/report-node-coverage@FULL_COMMIT_SHA
  with:
    measurement: ${{ steps.tests.outputs.measurement }}
```

The run action defaults to the checkout root and reads `policy` relative to
that project. For example, a project can use this `.github/node-coverage.json`.

```json
{
  "version": 1,
  "source_roots": ["src"],
  "excluded": {},
  "test_files": ["test/*.test.mjs"],
  "minimum_tests": 1,
  "gates": [
    {"name": "overall", "patterns": ["**"], "min_lines": 85, "min_functions": 90}
  ]
}
```

Source roots select JavaScript files or directories containing `.js`, `.cjs`
and `.mjs` files. Map each excluded path to a reason. Omit `test_files` for
Node's default test discovery. Gate patterns match project-relative paths with
Python fnmatch syntax. Each gate uses the combined counters of matching files.
Use `"gates": []` to report the totals without enforcing percentages.

Reserve the project's `coverage/` for these outputs. The run produces
`measurement.json`, `lcov.info` and JUnit `tests.xml`. The report adds
`summary.json`, `summary.md` and an HTML index of uncovered lines. Pass
`scope-note` for project context. The caller controls artifact uploads.

When moving from the earlier summary-only action, upgrade both pins together
and replace the evaluated `report` input with the run step's `measurement`.
Native coverage counts anonymous functions. Review the measured source and
previous thresholds when changing collectors.

## Set up Flutter, check quality and report coverage

After checkout, use Bash and Python 3. `setup-flutter` reads an exact stable
version from `.fvmrc`, checks for a nonempty `pubspec.yaml` and `pubspec.lock`,
and verifies the installed SDK. It caches the SDK and pub downloads. Set
`cache-mode: restore-only` in parallel jobs that should read the same caches
without saving them. A cache miss still installs the pinned SDK.

```yaml
- uses: tonypottera24/github-actions/actions/setup-flutter@FULL_COMMIT_SHA
- run: flutter --no-version-check pub get --enforce-lockfile
- uses: tonypottera24/github-actions/actions/check-flutter-quality@FULL_COMMIT_SHA
- uses: tonypottera24/github-actions/actions/run-flutter-coverage@FULL_COMMIT_SHA
  id: measured
- uses: tonypottera24/github-actions/actions/report-flutter-coverage@FULL_COMMIT_SHA
  id: report
  with:
    lcov: ${{ steps.measured.outputs.lcov }}
```

The caller resolves dependencies once. For a subdirectory, set `directory`
on setup, quality and measurement and `working-directory` on the install step.
When migrating, replace the old `workspace` input with `directory` and the
`format` and `analyze` switches with the quality step. It checks Dart formatting
in `lib/`, `test/` and `integration_test/` when present, then runs Flutter analysis.

The test step runs once and exports `steps.measured.outputs.lcov` on success.
The reporter reads that file or an LCOV file relative to the checkout without
requiring Flutter. It writes line and branch totals to the job summary and
exports `steps.report.outputs.summary` for upload. Only measured sources
appear in the totals. The caller chooses retention and any coverage thresholds.

## Run iOS simulator tests

Call `actions/run-ios-simulator-tests` after checkout on a macOS runner with
Xcode, Python 3, and an iOS simulator runtime installed. By default the action
uses the active Xcode and the newest available installed iOS runtime that
supports an iPhone and is no newer than the selected simulator SDK's major
and minor version. The caller handles project dependencies, build settings,
and test cases.

```yaml
- uses: tonypottera24/github-actions/actions/run-ios-simulator-tests@FULL_COMMIT_SHA
  id: ios-tests
  with:
    test-script: ios/scripts/test.sh
```

For an exact destination, supply both `device-type` and `runtime`, using
identifiers from `xcrun simctl list devicetypes` and `xcrun simctl list runtimes`.

The action creates and boots a dedicated simulator, then runs the Bash script
from the caller's checkout with `IOS_SIMULATOR_UDID` and `IOS_TEST_RESULTS_DIR`.
Pass the identifier to `xcodebuild` and write test logs or `.xcresult` bundles
to the results directory. The action removes its simulator after the script
exits and forwards test failures. Use the `results` output to upload artifacts
from the workflow.

For local use, run the action's `run.py` from the caller's checkout with
`--test-script`. The optional `--device-type` and `--runtime` flags select an
exact destination when supplied together. Set `--results-root` to place the
results under an existing directory.

## Specification validation

Pin [`lib/spec_validation.py`](lib/spec_validation.py) to a reviewed commit and
copy it alongside the consuming specification checker for offline validation.
The library checks catalog structure, local Markdown links, adoption manifests,
and the common PR declaration fields. The caller supplies its identifier
patterns, approved impact values, and trusted repository names. It applies its
own evidence URL rules, required adoptions, and workflow pin checks.

## Update the CI dependency lockfile

The CI workflow uses `$/actions/...` so GitHub resolves each action at the
workflow commit and can follow dependencies inside composite actions.
The lockfile covers this repository's workflow. Callers that use these
actions manage the dependencies of their own workflows.

After changing a workflow or an action dependency, use the
[GitHub CLI extension](https://github.com/github/gh-actions-lock) to
regenerate and verify the lockfile. Keep the existing full commit references
in the workflow so callers can review the selected revisions inline.

```sh
gh actions-lock --no-narrow
gh actions-lock --verify
```

Review `.github/workflows/actions.lock` with the workflow change. Check
transitive dependencies too, including the cache action that Flutter uses.
