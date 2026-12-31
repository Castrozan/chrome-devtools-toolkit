import json
import os
import re
import signal
import subprocess
import sys
from pathlib import Path

import chrome_consent_macos_dialog as dialog


def interruption(signum, frame):
    raise InterruptedError("Consent attempt ended")


def run_tool(*arguments, timeout=15):
    result = subprocess.run(arguments, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"{arguments[0]} failed")
    return result.stdout.strip()


def is_managed_chrome(executable, configured):
    return re.fullmatch(f"(/nix/store/[^/]+)?{re.escape(configured)}", executable)


def current_target(configuration):
    profile_owner = os.readlink(
        Path(configuration["profileDirectory"]) / "SingletonLock"
    )
    process_identifier = profile_owner.rpartition("-")[2]
    executable = run_tool("/bin/ps", "-o", "comm=", "-p", process_identifier)
    if not is_managed_chrome(executable, configuration["chromeExecutable"]):
        raise RuntimeError("The managed Chrome Global profile is not open")
    return {
        "pid": int(process_identifier),
        "process_start": run_tool("/bin/ps", "-o", "lstart=", "-p", process_identifier),
    }


def dismiss_failed_attempt(chrome):
    try:
        dialog.cancel_every_dialog(chrome)
    except (OSError, RuntimeError) as error:
        print(
            f"chrome-consent: Could not dismiss own pending dialog: {error}",
            file=sys.stderr,
        )


def close_notice(chrome):
    try:
        dialog.close_notice(chrome)
    except RuntimeError as error:
        print(
            f"chrome-consent: Could not close the automation notice: {error}",
            file=sys.stderr,
        )


def watch(configuration, timeout):
    chrome = dialog.ChromeWindows(current_target(configuration)["pid"])
    if not chrome.open():
        raise RuntimeError("Chrome Global has no open window")
    dialog.cancel_every_dialog(chrome)
    print("ready", flush=True)
    try:
        dialog.accept(chrome, timeout)
    except BaseException:
        dismiss_failed_attempt(chrome)
        raise
    close_notice(chrome)


def main(arguments):
    os.umask(0o077)
    configuration = json.loads(Path(arguments[0]).read_text())
    if arguments[1:] == ["close-notice"]:
        close_notice(dialog.ChromeWindows(current_target(configuration)["pid"]))
    elif len(arguments) == 3 and arguments[1] == "watch":
        watch(configuration, float(arguments[2]))
    else:
        raise ValueError("Expected one bounded watch invocation or close-notice")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interruption)
    signal.signal(signal.SIGINT, interruption)
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"chrome-consent: {error}", file=sys.stderr)
        sys.exit(1)
