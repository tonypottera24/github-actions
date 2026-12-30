"""Require the pinned, checksum-verified CLI before exposing it to caller steps."""

import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1] / "actions" / "setup-terraform"))
import setup_terraform as setup


class TerraformSetupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.workspace = self.root / "checkout"
        self.workspace.mkdir()
        self.runner = self.root / "runner"
        self.runner.mkdir()
        (self.workspace / ".terraform-version").write_text("1.17.0\n")
        self.archive_name = "terraform_1.17.0_linux_amd64.zip"
        self.archive = self.package()
        self.manifest = self.sums(self.archive)
        self.urls = []
        self.env = {
            "TERRAFORM_VERSION_FILE": ".terraform-version",
            "GITHUB_WORKSPACE": str(self.workspace),
            "RUNNER_TEMP": str(self.runner),
            "GITHUB_PATH": str(self.root / "path"),
            "GITHUB_OUTPUT": str(self.root / "output"),
        }
        self.enterContext(patch.dict(os.environ, self.env))
        self.enterContext(patch.object(setup.platform, "system", return_value="Linux"))
        self.enterContext(
            patch.object(setup.platform, "machine", return_value="x86_64")
        )
        self.enterContext(
            patch.object(setup.urllib.request, "urlopen", side_effect=self.response)
        )

    def package(self, version="1.17.0", platform="linux_amd64", name="terraform"):
        data = io.BytesIO()
        identity = json.dumps(dict(terraform_version=version, platform=platform))
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr(name, f"#!/bin/sh\nprintf '%s\\n' '{identity}'\n")
        return data.getvalue()

    def sums(self, archive):
        return f"{hashlib.sha256(archive).hexdigest()}  {self.archive_name}\n".encode()

    def response(self, url, timeout):
        self.assertEqual(timeout, 120)
        self.urls.append(url)
        return io.BytesIO(
            self.manifest if url.endswith("_SHA256SUMS") else self.archive
        )

    def assert_unpublished(self):
        self.assertFalse((self.root / "path").exists())
        self.assertFalse((self.root / "output").exists())

    def test_verified_cli_is_installed_on_cold_and_populated_provider_caches(self):
        for warm in (False, True):
            with self.subTest(warm=warm):
                cache = self.runner / "terraform-provider-cache"
                if warm:
                    cache.mkdir()
                    (cache / "provider").write_bytes(b"existing provider")
                setup.main()
                installed = Path((self.root / "path").read_text().splitlines()[-1])
                self.assertEqual(
                    (installed / "terraform").read_bytes(),
                    zipfile.ZipFile(io.BytesIO(self.archive)).read("terraform"),
                )
                self.assertEqual(
                    json.loads(
                        subprocess.check_output(
                            [str(installed / "terraform"), "version", "-json"],
                            text=True,
                        )
                    )["terraform_version"],
                    "1.17.0",
                )
                self.assertEqual(
                    (self.root / "output").read_text().splitlines()[-1],
                    "terraform-version=1.17.0",
                )
                if warm:
                    self.assertEqual(
                        (cache / "provider").read_bytes(), b"existing provider"
                    )
        self.assertEqual(
            self.urls,
            [
                url
                for _ in range(2)
                for url in (
                    "https://releases.hashicorp.com/terraform/1.17.0/terraform_1.17.0_SHA256SUMS",
                    "https://releases.hashicorp.com/terraform/1.17.0/terraform_1.17.0_linux_amd64.zip",
                )
            ],
        )

    def test_missing_or_nonexact_versions_fail_before_download(self):
        for version in (
            "",
            "latest",
            "1.17",
            ">= 1.17.0",
            "1.17.0\n1.16.0",
            "1.17.0/../../other",
        ):
            with self.subTest(version=version):
                (self.workspace / ".terraform-version").write_text(version)
                with self.assertRaises(ValueError):
                    setup.main()
        (self.workspace / ".terraform-version").unlink()
        with self.assertRaises(FileNotFoundError):
            setup.main()
        self.assertEqual(self.urls, [])
        self.assert_unpublished()

    def test_external_version_file_and_unsupported_runner_fail_before_download(self):
        with patch.dict(os.environ, TERRAFORM_VERSION_FILE="../other"):
            with self.assertRaisesRegex(ValueError, "inside the caller checkout"):
                setup.main()
        with patch.object(setup.platform, "machine", return_value="aarch64"):
            with self.assertRaisesRegex(ValueError, "Linux x86_64"):
                setup.main()
        self.assertEqual(self.urls, [])
        self.assert_unpublished()

    def test_checksum_mismatch_fails_before_binary_execution(self):
        self.archive += b"corrupt"
        with patch.object(setup.subprocess, "check_output") as execute:
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                setup.main()
        execute.assert_not_called()
        self.assert_unpublished()

    def test_checksum_manifest_must_select_one_exact_platform_archive(self):
        for manifest in (
            b"",
            b"not-a-digest  " + self.archive_name.encode(),
            self.manifest.replace(b"linux_amd64", b"linux_arm64"),
            self.manifest * 2,
        ):
            with self.subTest(manifest=manifest):
                self.manifest = manifest
                with self.assertRaisesRegex(ValueError, "exact archive once"):
                    setup.main()
        self.assert_unpublished()

    def test_download_failure_is_not_replaced_by_a_system_binary(self):
        with patch.object(
            setup.urllib.request,
            "urlopen",
            side_effect=urllib.error.URLError("unavailable"),
        ):
            with self.assertRaises(urllib.error.URLError):
                setup.main()
        self.assert_unpublished()

    def test_invalid_archive_and_wrong_cli_identity_are_not_published(self):
        for archive in (
            b"not a zip",
            self.package(name="different"),
            self.package(version="1.16.0"),
            self.package(platform="linux_arm64"),
        ):
            with self.subTest(archive=hashlib.sha256(archive).hexdigest()):
                self.archive, self.manifest = archive, self.sums(archive)
                with self.assertRaises((ValueError, zipfile.BadZipFile)):
                    setup.main()
                self.assert_unpublished()
                self.assertEqual(list(self.runner.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
