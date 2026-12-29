"""Run a caller's test script on a disposable iOS simulator."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from uuid import UUID


def run(checkout, script, device_type, runtime, results_root, github_output=None):
    checkout = checkout.resolve(strict=True)
    source = (checkout / script).resolve(strict=True)
    if script.is_absolute() or not source.is_relative_to(checkout) or not source.is_file():
        raise ValueError("The test script must be a relative file inside the checkout")

    results = Path(tempfile.mkdtemp(prefix="ios-simulator-", dir=results_root.resolve()))
    print(f"iOS simulator test results: {results}", flush=True)
    if github_output:
        with github_output.open("a", encoding="utf-8") as output:
            print(f"results={results}", file=output)

    simctl = ["xcrun", "simctl"]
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
            env={**os.environ, "IOS_SIMULATOR_UDID": device, "IOS_TEST_RESULTS_DIR": str(results)},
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
    parser.add_argument("--device-type", required=True)
    parser.add_argument("--runtime", required=True)
    parser.add_argument("--test-script", type=Path, required=True)
    parser.add_argument("--results-root", type=Path, default=os.environ.get("RUNNER_TEMP", tempfile.gettempdir()))
    args = parser.parse_args()
    github_output = os.environ.get("GITHUB_OUTPUT")
    try:
        run(
            Path(os.environ.get("GITHUB_WORKSPACE", ".")),
            args.test_script,
            args.device_type,
            args.runtime,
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
