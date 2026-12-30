import json
import os
import signal
import subprocess
import sys
from pathlib import Path


DIALOG_SCRIPT = Path(__file__).with_name("chrome_consent_macos_dialog.js")


def interruption(signum, frame):
    raise InterruptedError("Consent attempt ended")


def run_tool(*arguments, timeout=15):
    result = subprocess.run(arguments, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"{arguments[0]} failed")
    return result.stdout.strip()


def current_target(configuration):
    profile_owner = os.readlink(
        Path(configuration["profileDirectory"]) / "SingletonLock"
    )
    process_identifier = profile_owner.rpartition("-")[2]
    executable = run_tool("/bin/ps", "-o", "comm=", "-p", process_identifier)
    if executable != configuration["chromeExecutable"]:
        raise RuntimeError("The managed Chrome Global profile is not open")
    return {
        "pid": int(process_identifier),
        "process_start": run_tool("/bin/ps", "-o", "lstart=", "-p", process_identifier),
    }


def control_dialog(target, operation, seconds=0):
    return json.loads(
        run_tool(
            "/usr/bin/osascript",
            "-l",
            "JavaScript",
            str(DIALOG_SCRIPT),
            operation,
            str(target["pid"]),
            str(seconds),
            timeout=seconds + 15,
        )
    )


def dismiss_failed_attempt(target):
    try:
        control_dialog(target, "cancel")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(
            f"chrome-consent: Could not dismiss own pending dialog: {error}",
            file=sys.stderr,
        )


def close_notice(target):
    try:
        control_dialog(target, "close-notice")
    except (ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(
            f"chrome-consent: Could not close the automation notice: {error}",
            file=sys.stderr,
        )


def watch(configuration, timeout):
    target = current_target(configuration)
    if not control_dialog(target, "inspect")["windows"]:
        raise RuntimeError("Chrome Global has no open window")
    control_dialog(target, "cancel")
    print("ready", flush=True)
    try:
        control_dialog(target, "accept", timeout)
    except BaseException:
        dismiss_failed_attempt(target)
        raise
    close_notice(target)


def main(arguments):
    os.umask(0o077)
    if len(arguments) != 3 or arguments[1] != "watch":
        raise ValueError("Expected one bounded watch invocation")
    configuration = json.loads(Path(arguments[0]).read_text())
    watch(configuration, float(arguments[2]))


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interruption)
    signal.signal(signal.SIGINT, interruption)
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"chrome-consent: {error}", file=sys.stderr)
        sys.exit(1)
