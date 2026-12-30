import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

RUNNER_PATH = (
    Path(__file__).resolve().parents[1] / "actions/run-ios-simulator-tests/run.py"
)
SPEC = importlib.util.spec_from_file_location("ios_simulator_tests", RUNNER_PATH)
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)

DEVICE = "C83985D8-D0CD-4184-A915-365D8F66E1B0"


class IOSSimulatorRunnerTests(unittest.TestCase):
    def test_selects_an_installed_iphone_for_the_active_xcode(self):
        iphone = {"productFamily": "iPhone", "identifier": "iphone"}
        ipad = {"productFamily": "iPad", "identifier": "ipad"}
        available_ios = {
            "platform": "iOS",
            "isAvailable": True,
            "supportedDeviceTypes": [ipad, iphone],
        }
        inventory = {
            "runtimes": [
                {**available_ios, "version": "27.10.1", "identifier": "installed-ios"},
                {**available_ios, "version": "27.9", "identifier": "older-ios"},
                {
                    **available_ios,
                    "version": "27.11",
                    "identifier": "requires-newer-xcode",
                },
                {
                    **available_ios,
                    "version": "27.10.2",
                    "identifier": "unavailable-ios",
                    "isAvailable": False,
                },
                {
                    **available_ios,
                    "version": "27.10.3",
                    "identifier": "ipad-only",
                    "supportedDeviceTypes": [ipad],
                },
                {
                    **available_ios,
                    "version": "27.10.4",
                    "identifier": "not-ios",
                    "platform": "tvOS",
                },
            ]
        }
        with patch.object(
            runner.subprocess,
            "check_output",
            side_effect=["27.10\n", json.dumps(inventory)],
        ) as query:
            self.assertEqual(runner.installed_iphone(), ("iphone", "installed-ios"))
        self.assertEqual(
            [invocation.args[0] for invocation in query.call_args_list],
            [
                ["xcrun", "--sdk", "iphonesimulator", "--show-sdk-version"],
                ["xcrun", "simctl", "list", "runtimes", "--json"],
            ],
        )

    def test_missing_runtime_fails_without_trying_to_install_one(self):
        with patch.object(
            runner.subprocess,
            "check_output",
            side_effect=["27.2\n", '{"runtimes": []}'],
        ) as query:
            with self.assertRaisesRegex(
                ValueError, "No available installed iPhone simulator runtime"
            ):
                runner.installed_iphone()
        self.assertEqual(query.call_count, 2)

    def test_publishes_results_and_cleans_up_after_a_test_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            script = root / "test.sh"
            script.write_text("exit 42\n")
            output = root / "github-output"

            def run_command(command, **kwargs):
                if command[0] == "bash":
                    self.assertEqual(kwargs["cwd"], root)
                    self.assertEqual(kwargs["env"]["IOS_SIMULATOR_UDID"], DEVICE)
                    results = kwargs["env"]["IOS_TEST_RESULTS_DIR"]
                    self.assertEqual(output.read_text(), f"results={results}\n")
                    self.assertTrue(Path(results).is_dir())
                    raise subprocess.CalledProcessError(42, command)

            with (
                patch.object(
                    runner.subprocess, "check_output", return_value=DEVICE + "\n"
                ),
                patch.object(
                    runner.subprocess, "run", side_effect=run_command
                ) as execute,
                self.assertRaises(subprocess.CalledProcessError) as failure,
            ):
                runner.run(
                    root, Path("test.sh"), "device-type", "runtime", root, output
                )

            self.assertEqual(failure.exception.returncode, 42)
            self.assertEqual(
                [invocation.args[0] for invocation in execute.call_args_list],
                [
                    ["xcrun", "simctl", "boot", DEVICE],
                    ["xcrun", "simctl", "bootstatus", DEVICE, "-b"],
                    ["bash", str(script)],
                    ["xcrun", "simctl", "shutdown", DEVICE],
                    ["xcrun", "simctl", "delete", DEVICE],
                ],
            )

    def test_script_outside_checkout_is_rejected_before_creating_a_device(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            checkout = root / "checkout"
            checkout.mkdir()
            outside = root / "test.sh"
            outside.touch()
            (checkout / "test.sh").symlink_to(outside)

            with (
                patch.object(runner.subprocess, "check_output") as create,
                self.assertRaisesRegex(ValueError, "inside the checkout"),
            ):
                runner.run(checkout, Path("test.sh"), "device-type", "runtime", root)
            create.assert_not_called()
