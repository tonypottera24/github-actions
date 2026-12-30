"""Build native GitHub cache identities for a Rust workspace."""

import hashlib
import json
import os
import re
import tomllib
import uuid
from pathlib import Path


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def cargo_download_identity(workspace):
    lock = tomllib.loads((workspace / "Cargo.lock").read_text())
    # Local package versions and compiler settings do not change locked downloads.
    packages = sorted(
        (
            {
                key: package[key]
                for key in ("name", "version", "source", "checksum")
                if key in package
            }
            for package in lock["package"]
            if "source" in package
        ),
        key=lambda package: (package["source"], package["name"], package["version"]),
    )
    config = workspace / ".cargo/config.toml"
    sources = tomllib.loads(config.read_text()) if config.is_file() else {}
    return digest(
        {
            "packages": packages,
            "sources": {
                key: sources[key]
                for key in ("source", "registries", "registry")
                if key in sources
            },
        }
    )


def configuration(env):
    for name in (
        "DEPENDENCY_CACHE_WRITE",
        "DEPENDENCY_CACHE_MAINTENANCE",
        "CACHE_PRUNE_TARGET",
        "CACHE_INLINE_TARGET_CLEANUP",
    ):
        if env[name] not in {"true", "false"}:
            raise ValueError(f"{name} must be true or false")
    if (
        env["DEPENDENCY_CACHE_MAINTENANCE"] == "true"
        and env["DEPENDENCY_CACHE_WRITE"] != "true"
    ):
        raise ValueError("cache-maintenance requires cache-write=true")

    environment = env["CACHE_ENVIRONMENT"]
    if environment not in {"host", "ci-image"}:
        raise ValueError("Unsupported Rust cache environment")
    if environment != "host" and (
        env["CACHE_PRUNE_TARGET"] == "true"
        or env["CACHE_INLINE_TARGET_CLEANUP"] == "true"
    ):
        raise ValueError("Target pruning and inline cleanup require a host workspace")
    identity = env["CACHE_COMPILER_IDENTITY"]
    target_inputs = env["CACHE_TARGET_INPUTS"]
    if not all(
        re.fullmatch(r"[a-f0-9]{64}", value) for value in (identity, target_inputs)
    ):
        raise ValueError("Missing compiler or workspace identity")
    namespace = env["CACHE_TARGET_NAMESPACE"]
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9.]+)*", namespace):
        raise ValueError("Invalid Rust cache namespace")

    workspace = Path(env["CACHE_WORKSPACE"]).resolve()
    if not workspace.is_relative_to(Path(env["GITHUB_WORKSPACE"]).resolve()):
        raise ValueError("Rust cache workspace escapes GITHUB_WORKSPACE")
    home = Path(env["CACHE_HOME"])
    platform = env["RUNNER_OS"] + "-" + env["RUNNER_ARCH"]
    target_key = f"rust-target-{platform}-{identity}-{namespace}-{target_inputs}"
    if environment == "ci-image":
        target_key = f"ci-target-{platform}-{identity}-{target_inputs}"
    result = {
        "cargo-key": f"cargo-downloads-{platform}-{cargo_download_identity(workspace)}",
        "cargo-paths": f"{home / 'registry'}\n{home / 'git'}",
        "target-key": target_key,
        "target-paths": str(workspace / "target"),
    }
    if environment == "host":
        pruner = "cargo-autoprune-0.1.2"
        result["pruner-key"] = f"{pruner}-v1-{platform}-{identity}"
        result["pruner-paths"] = str(
            Path(env["RUNNER_TEMP"]) / pruner / identity / "cargo-autoprune"
        )
    return result


if __name__ == "__main__":
    result = configuration(os.environ)
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        for name, value in result.items():
            delimiter = uuid.uuid4().hex
            print(f"{name}<<{delimiter}\n{value}\n{delimiter}", file=output)
