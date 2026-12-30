"""Run a caller's test script on a disposable iOS simulator."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import UUID


def installed_iphone():
    sdk = subprocess.check_output(
        ["xcrun", "--sdk", "iphonesimulator", "--show-sdk-version"],
        text=True,
        timeout=30,
    ).strip()
    inventory = subprocess.check_output(
        ["xcrun", "simctl", "list", "runtimes", "--json"], text=True, timeout=60
    )
    sdk_major_minor = tuple(map(int, sdk.split(".")[:2]))
    candidates = []
    for runtime in json.loads(inventory)["runtimes"]:
        if runtime["platform"] != "iOS" or not runtime["isAvailable"]:
            continue
        version = tuple(map(int, runtime["version"].split(".")))
        if version[:2] > sdk_major_minor:
            continue
        supported_devices = runtime["supportedDeviceTypes"]
        iphone = next(
            (
                device
                for device in supported_devices
                if device["productFamily"] == "iPhone"
            ),
            None,
        )
        if iphone:
            candidates.append((version, iphone["identifier"], runtime["identifier"]))

    if not candidates:
        raise ValueError(
            f"No available installed iPhone simulator runtime for the iOS {sdk} SDK"
        )
    _, device_type, runtime = max(candidates, key=lambda candidate: candidate[0])
    return device_type, runtime


def run(checkout, script, device_type, runtime, results_root, github_output=None):
    checkout = checkout.resolve(strict=True)
    source = (checkout / script).resolve(strict=True)
    if (
        script.is_absolute()
        or not source.is_relative_to(checkout)
        or not source.is_file()
    ):
        raise ValueError("The test script must be a relative file inside the checkout")

    results = Path(
        tempfile.mkdtemp(prefix="ios-simulator-", dir=results_root.resolve())
    )
    print(f"iOS simulator test results: {results}", flush=True)
    if github_output:
        with github_output.open("a", encoding="utf-8") as output:
            print(f"results={results}", file=output)

    simctl = ["xcrun", "simctl"]
    print(f"Creating iOS simulator: {device_type} on {runtime}", flush=True)
    device = subprocess.check_output(
        [*simctl, "create", results.name, device_type, runtime],
        text=True,
        timeout=60,
    ).strip()
    UUID(device)
    try:
        subprocess.run([*simctl, "boot", device], check=True, timeout=60)
        subprocess.run([*simctl, "bootstatus", device, "-b"], check=True, timeout=180)
        subprocess.run(
            ["bash", str(source)],
            cwd=checkout,
            env={
                **os.environ,
                "IOS_SIMULATOR_UDID": device,
                "IOS_TEST_RESULTS_DIR": str(results),
            },
            check=True,
        )
    finally:
        try:
            subprocess.run(
                [*simctl, "shutdown", device],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=30,
            )
        finally:
            subprocess.run([*simctl, "delete", device], check=True, timeout=60)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device-type")
    parser.add_argument("--runtime")
    parser.add_argument("--test-script", type=Path, required=True)
    parser.add_argument(
        "--results-root",
        type=Path,
        default=os.environ.get("RUNNER_TEMP", tempfile.gettempdir()),
    )
    args = parser.parse_args()
    if bool(args.device_type) != bool(args.runtime):
        parser.error("--device-type and --runtime must be supplied together")
    github_output = os.environ.get("GITHUB_OUTPUT")
    try:
        device_type, runtime = (
            (args.device_type, args.runtime) if args.runtime else installed_iphone()
        )
        run(
            Path(os.environ.get("GITHUB_WORKSPACE", ".")),
            args.test_script,
            device_type,
            runtime,
            args.results_root,
            Path(github_output) if github_output else None,
        )
    except subprocess.CalledProcessError as error:
        print(f"iOS simulator tests: {error}", file=sys.stderr)
        return error.returncode
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"iOS simulator tests: {error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
