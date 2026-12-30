import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "actions" / "rust-cache"))
from cache_keys import configuration


class CacheKeysTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.lock = self.root / "Cargo.lock"
        self.lock.write_text(
            "version = 4\n"
            '[[package]]\nname = "local"\nversion = "1.0.0"\n'
            '[[package]]\nname = "itoa"\nversion = "1.0.18"\n'
            'source = "registry+https://github.com/rust-lang/crates.io-index"\n'
        )
        self.env = {
            "GITHUB_WORKSPACE": str(self.root),
            "RUNNER_OS": "Linux",
            "RUNNER_ARCH": "X64",
            "RUNNER_TEMP": str(self.root / "temp"),
            "DEPENDENCY_CACHE_WRITE": "true",
            "DEPENDENCY_CACHE_MAINTENANCE": "false",
            "CACHE_WORKSPACE": str(self.root),
            "CACHE_HOME": "~/.cargo",
            "CACHE_ENVIRONMENT": "host",
            "CACHE_COMPILER_IDENTITY": "a" * 64,
            "CACHE_TARGET_INPUTS": "b" * 64,
            "CACHE_TARGET_NAMESPACE": "default",
            "CACHE_PRUNE_TARGET": "false",
            "CACHE_INLINE_TARGET_CLEANUP": "false",
        }

    def test_compiler_and_build_inputs_only_invalidate_targets(self):
        keys = configuration(self.env)
        for name in ("CACHE_COMPILER_IDENTITY", "CACHE_TARGET_INPUTS"):
            with self.subTest(input=name):
                changed = configuration({**self.env, name: "c" * 64})
                self.assertEqual(changed["cargo-key"], keys["cargo-key"])
                self.assertNotEqual(changed["target-key"], keys["target-key"])

    def test_downloads_follow_external_dependencies(self):
        keys = configuration(self.env)
        self.lock.write_text(self.lock.read_text().replace("1.0.0", "2.0.0"))
        self.assertEqual(configuration(self.env)["cargo-key"], keys["cargo-key"])
        self.lock.write_text(self.lock.read_text().replace("1.0.18", "1.0.19"))
        self.assertNotEqual(configuration(self.env)["cargo-key"], keys["cargo-key"])

    def test_image_and_host_reuse_only_download_identity(self):
        host = configuration(self.env)
        home = self.root / "image-cargo"
        image = configuration(
            {**self.env, "CACHE_ENVIRONMENT": "ci-image", "CACHE_HOME": str(home)}
        )
        self.assertEqual(host["cargo-key"], image["cargo-key"])
        self.assertNotEqual(host["target-key"], image["target-key"])
        self.assertEqual(image["cargo-paths"], f"{home / 'registry'}\n{home / 'git'}")

    def test_cache_maintenance_requires_write_permission(self):
        with self.assertRaisesRegex(ValueError, "requires cache-write"):
            configuration(
                {
                    **self.env,
                    "DEPENDENCY_CACHE_WRITE": "false",
                    "DEPENDENCY_CACHE_MAINTENANCE": "true",
                }
            )


if __name__ == "__main__":
    unittest.main()
