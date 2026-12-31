import json
import os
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
    within_bundle = len(Path("Google Chrome.app/Contents/MacOS/Google Chrome").parts)
    return (
        Path(executable).parts[-within_bundle:]
        == Path(configured).parts[-within_bundle:]
    )


def profile_owner(profile_directory):
    try:
        owner = os.readlink(Path(profile_directory) / "SingletonLock")
    except FileNotFoundError:
        raise RuntimeError(
            "Chrome Global is closed; open it with summon-chrome-global"
        ) from None
    return owner.rpartition("-")[2]


def current_target(configuration):
    process_identifier = profile_owner(configuration["profileDirectory"])
    try:
        executable = run_tool("/bin/ps", "-o", "comm=", "-p", process_identifier)
    except RuntimeError:
        raise RuntimeError(
            f"Chrome Global is closed: process {process_identifier} left its profile "
            "lock behind; open it with summon-chrome-global"
        ) from None
    if not is_managed_chrome(executable, configuration["chromeExecutable"]):
        raise RuntimeError(
            f"The Chrome Global profile is held by process {process_identifier}, "
            f"which is not Google Chrome: {executable}"
        )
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
