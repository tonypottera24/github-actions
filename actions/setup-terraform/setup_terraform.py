"""Install an exact HashiCorp Terraform release before publishing its path."""

import hashlib
import io
import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path


def download(url):
    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


def install(version_file, workspace, runner_temp):
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise ValueError("Terraform setup requires a Linux x86_64 runner")
    workspace = workspace.resolve()
    relative = Path(version_file)
    source = (workspace / relative).resolve()
    if relative.is_absolute() or not source.is_relative_to(workspace):
        raise ValueError("Terraform version file must be inside the caller checkout")
    version = source.read_text().strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError(
            "Terraform version file must contain one exact release version"
        )
    archive_name = f"terraform_{version}_linux_amd64.zip"
    base = f"https://releases.hashicorp.com/terraform/{version}"
    sums = download(f"{base}/terraform_{version}_SHA256SUMS").decode("ascii")
    matches = [
        line.split()[0]
        for line in sums.splitlines()
        if len(line.split()) == 2 and line.split()[1] == archive_name
    ]
    if len(matches) != 1 or not re.fullmatch(r"[a-f0-9]{64}", matches[0]):
        raise ValueError(
            "Terraform checksum manifest must identify the exact archive once"
        )
    archive = download(f"{base}/{archive_name}")
    if hashlib.sha256(archive).hexdigest() != matches[0]:
        raise ValueError("Terraform archive checksum mismatch")
    directory = Path(tempfile.mkdtemp(prefix="terraform-", dir=runner_temp)).resolve()
    try:
        binary = directory / "terraform"
        with zipfile.ZipFile(io.BytesIO(archive)) as package:
            entries = [
                entry for entry in package.infolist() if entry.filename == "terraform"
            ]
            if len(entries) != 1 or entries[0].is_dir():
                raise ValueError("Terraform archive must contain one executable")
            binary.write_bytes(package.read(entries[0]))
        binary.chmod(0o755)
        result = subprocess.check_output(
            [str(binary), "version", "-json"], cwd=directory, text=True, timeout=30
        )
        identity = json.loads(result)
        if (
            identity.get("terraform_version") != version
            or identity.get("platform") != "linux_amd64"
        ):
            raise ValueError(
                "Installed Terraform version or platform does not match the pin"
            )
    except BaseException:
        shutil.rmtree(directory)
        raise
    return version, directory


def main():
    version, directory = install(
        os.environ["TERRAFORM_VERSION_FILE"],
        Path(os.environ["GITHUB_WORKSPACE"]),
        Path(os.environ["RUNNER_TEMP"]),
    )
    with open(os.environ["GITHUB_PATH"], "a") as output:
        output.write(f"{directory}\n")
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        output.write(f"terraform-version={version}\n")
    print(f"Verified Terraform {version} for linux_amd64")


if __name__ == "__main__":
    main()
