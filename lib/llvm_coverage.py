"""Verify and merge LLVM profiles and export coverage for their build objects."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path


def workspace_path(workspace, relative):
    path = workspace / relative
    if (
        relative.is_absolute()
        or ".." in relative.parts
        or any(c in str(path) for c in "\r\n")
    ):
        raise ValueError(f"Expected a path inside the checkout: {relative}")
    if path.resolve() != path or path == workspace:
        raise ValueError(f"Expected a checkout path without symlinks: {relative}")
    return path


def unique_keys(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError(f"Duplicate manifest key: {name}")
        result[name] = value
    return result


def verified_files(workspace, entries):
    if not isinstance(entries, dict) or not entries:
        raise ValueError("Expected a nonempty mapping of file paths to SHA-256 digests")
    files = set()
    for name, digest in sorted(entries.items()):
        path = workspace_path(workspace, Path(name))
        if path in files:
            raise ValueError(f"Invalid or duplicate coverage input: {name}")
        if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError(f"Invalid SHA-256 digest: {name}")
        if not path.is_file():
            raise ValueError(f"Missing coverage input: {name}")
        with path.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != digest:
                raise ValueError(f"Coverage input digest differs: {name}")
        files.add(path)
    return sorted(files)


def merge_profiles(profdata, profiles, destination):
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        listing = Path(temporary) / "profiles.txt"
        # Explicit unit weights keep commas in absolute filenames unambiguous.
        listing.write_text(
            "".join(f"1,{path}\n" for path in profiles), encoding="utf-8"
        )
        subprocess.run(
            [
                profdata,
                "merge",
                "-sparse",
                "--failure-mode=any",
                "--input-files",
                listing,
                "-o",
                destination,
            ],
            check=True,
        )


def export_coverage(cov, objects, report_directory, title):
    profile = report_directory / "coverage.profdata"
    command = [objects[0], f"-instr-profile={profile}"]
    command.extend(f"-object={path}" for path in objects[1:])
    with (report_directory / "summary.json").open("wb") as output:
        subprocess.run(
            [cov, "export", *command, "-summary-only"], stdout=output, check=True
        )
    with (report_directory / "coverage.txt").open("wb") as output:
        subprocess.run([cov, "report", *command], stdout=output, check=True)
    html = [
        cov,
        "show",
        *command,
        "-format=html",
        f"-output-dir={report_directory / 'html'}",
    ]
    if title:
        html.append(f"-project-title={title}")
    subprocess.run(html, check=True)


def run(
    workspace,
    manifest_path,
    llvm_bin,
    output_directory,
    *,
    export_reports=True,
    title="",
):
    workspace = workspace.resolve(strict=True)
    manifest = json.loads(
        workspace_path(workspace, manifest_path).read_text(encoding="utf-8"),
        object_pairs_hook=unique_keys,
    )
    if (
        not isinstance(manifest, dict)
        or set(manifest) != {"version", "profiles", "objects"}
        or type(manifest["version"]) is not int
        or manifest["version"] != 1
    ):
        raise ValueError(
            "Expected a version 1 LLVM coverage manifest with profiles and objects"
        )
    profiles = verified_files(workspace, manifest["profiles"])
    objects = verified_files(workspace, manifest["objects"])
    if set(profiles).intersection(objects):
        raise ValueError("Profiles and mapped objects must be distinct files")

    llvm_bin = (workspace / llvm_bin).resolve(strict=True)
    profdata = llvm_bin / "llvm-profdata"
    cov = llvm_bin / "llvm-cov"
    tools = (profdata, cov) if export_reports else (profdata,)
    for tool in tools:
        if not tool.is_file() or not os.access(tool, os.X_OK):
            raise ValueError(f"Missing executable LLVM tool: {tool}")

    output = workspace_path(workspace, output_directory)
    if output.exists():
        raise ValueError(
            f"Coverage output directory already exists: {output_directory}"
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temporary:
        report_directory = Path(temporary) / "report"
        report_directory.mkdir()
        merge_profiles(profdata, profiles, report_directory / "coverage.profdata")
        if export_reports:
            export_coverage(cov, objects, report_directory, title)
        if output.exists():
            raise ValueError(
                f"Coverage output directory already exists: {output_directory}"
            )
        report_directory.rename(output)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--llvm-bin", required=True, type=Path)
    parser.add_argument("--output-directory", required=True, type=Path)
    parser.add_argument("--export-reports", choices=("true", "false"), default="true")
    parser.add_argument("--title", default="")
    args = parser.parse_args()
    export_reports = args.export_reports == "true"
    try:
        output = run(
            args.workspace,
            args.manifest,
            args.llvm_bin,
            args.output_directory,
            export_reports=export_reports,
            title=args.title,
        )
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error)) from None
    if github_output := os.environ.get("GITHUB_OUTPUT"):
        with open(github_output, "a", encoding="utf-8") as file:
            file.write(f"profile={output / 'coverage.profdata'}\n")
            if export_reports:
                file.write(f"summary={output / 'summary.json'}\n")
    print(f"LLVM coverage written to {output}")


if __name__ == "__main__":
    main()
