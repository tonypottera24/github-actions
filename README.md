# GitHub Actions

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
