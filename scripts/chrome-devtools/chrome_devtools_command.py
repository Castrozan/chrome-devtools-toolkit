from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from chrome_devtools_arguments import (
    headless_requested,
    inspection_requested,
    validate_session_arguments,
    without_headless,
)
from chrome_devtools_attached_retention import keeps_attached_worker
from chrome_devtools_session import ChromeDevtoolsSession, WorkerBusyError
from chrome_devtools_connect import connect
from hidden_browser import HiddenBrowser


IDLE_WORKER_SECONDS = 1800
NOTICE_TIMEOUT_SECONDS = 10


@dataclass(frozen=True)
class ChromeDevtoolsConfiguration:
    upstream_executable: str
    home_directory: Path
    ffmpeg_executable: str
    chrome_executable: str
    consent_helper: tuple[str, ...] = ()

    @classmethod
    def read(cls, path):
        configuration = json.loads(path.read_text())
        return cls(
            configuration["upstreamExecutable"],
            Path(configuration["homeDirectory"]),
            configuration["ffmpegExecutable"],
            configuration["chromeExecutable"],
            tuple(configuration.get("consentHelper", ())),
        )

    @property
    def hidden_browser(self):
        return HiddenBrowser.in_home(self.chrome_executable, self.home_directory)

    def start_arguments(self, mode):
        arguments = [
            "--usageStatistics",
            "false",
            "--experimentalScreencast",
            "--experimentalFfmpegPath",
            self.ffmpeg_executable,
        ]
        if mode == "headless":
            return arguments + [
                "--wsEndpoint",
                self.hidden_browser.lease(os.getpid()),
            ]
        return arguments + [
            "--autoConnect",
            "--headless=false",
            "--userDataDir",
            str(self.home_directory / ".config/chrome-global"),
        ]


def upstream_command(configuration, session, arguments):
    return [
        configuration.upstream_executable,
        "--sessionId",
        session.identifier,
        *arguments,
    ]


def start_worker(configuration, session, mode, arguments=(), timeout=35):
    session.record_mode(mode, configuration.upstream_executable)
    command = upstream_command(
        configuration,
        session,
        ["start", *configuration.start_arguments(mode), *arguments],
    )
    result = subprocess.run(command, check=False, timeout=timeout).returncode
    if mode == "headless" and not result:
        configuration.hidden_browser.register(session.process_identifier())
    return result


def stop_worker(configuration, session, timeout=15):
    command = upstream_command(configuration, session, ["stop"])
    result = subprocess.run(command, check=False, timeout=timeout)
    if result.returncode:
        return result.returncode
    deadline = time.monotonic() + 5
    while session.running():
        if time.monotonic() >= deadline:
            raise RuntimeError("Chrome DevTools worker did not stop")
        time.sleep(0.05)
    session.clear()
    return 0


def end_idle_workers(configuration, session):
    for other in session.other_attached_sessions():
        if other.idle_seconds() < IDLE_WORKER_SECONDS:
            continue
        try:
            with other.locked():
                stop_worker(configuration, other)
        except (WorkerBusyError, RuntimeError, subprocess.TimeoutExpired) as error:
            print(
                f"Could not end the idle worker {other.identifier}: {error}",
                file=sys.stderr,
            )


def close_notice_shown_for_others(configuration, session):
    if sys.platform == "darwin" and session.other_attached_sessions():
        subprocess.run(
            [*configuration.consent_helper, "close-notice"],
            check=False,
            timeout=NOTICE_TIMEOUT_SECONDS,
        )


def unused_cleanup(session, operation):
    return operation == "cleanup" and (
        not session.automatic_cleanup or not session.state_file.exists()
    )


def inspect_worker(configuration, session, arguments, operation):
    if not arguments or arguments == ["--help"] or operation == "start":
        print(
            "Managed Chrome DevTools CLI: connect attaches to Chrome Global; "
            "connect verifies pages within 60 seconds, accepting Chrome's Allow prompt by itself. "
            "start --headless opens tabs in the one hidden browser all agents share. Workers start on demand. "
            "stop closes this worker; cleanup closes an agent-owned worker. "
            "The agent completion hook runs cleanup --keep-attached-for SECONDS for Herdr panes and Codex threads: "
            "it keeps an attached worker that was used within that time, so Chrome's consent survives between turns, "
            "and closes every other worker.\n",
            flush=True,
        )
    command = upstream_command(configuration, session, arguments or ["--help"])
    return os.execv(configuration.upstream_executable, command)


def start_requested_worker(configuration, session, arguments):
    mode = "headless" if headless_requested(arguments[1:]) else "attached"
    if mode == "attached":
        raise RuntimeError("Run connect to start an attached worker")
    return start_worker(
        configuration, session, mode, without_headless(arguments[1:])
    )


def invoke_browser(configuration, session, arguments, operation):
    with session.locked():
        if operation == "start":
            return start_requested_worker(configuration, session, arguments)
        if not session.running():
            if session.mode() == "attached":
                raise RuntimeError(
                    "Run connect before requesting attached browser tools"
                )
            result = start_worker(configuration, session, session.mode())
            if result:
                return result
        session.require_current_worker(configuration.upstream_executable)
        session.touch()
        command = upstream_command(configuration, session, arguments)
        return os.execv(configuration.upstream_executable, command)


def stop_or_clean_up_worker(configuration, session, arguments, operation):
    try:
        with session.locked():
            if operation == "cleanup" and keeps_attached_worker(session, arguments[1:]):
                return 0
            attached = session.mode() == "attached"
            result = stop_worker(configuration, session)
        if attached:
            end_idle_workers(configuration, session)
            close_notice_shown_for_others(configuration, session)
        return result
    except WorkerBusyError:
        if operation == "cleanup":
            return 0
        raise


def run_worker_operation(configuration, session, arguments, operation):
    if operation in ("stop", "cleanup"):
        return stop_or_clean_up_worker(configuration, session, arguments, operation)
    if inspection_requested(arguments, operation):
        return inspect_worker(configuration, session, arguments, operation)
    return invoke_browser(configuration, session, arguments, operation)


def main(configuration, arguments):
    session = ChromeDevtoolsSession.current(configuration.home_directory)
    operation = arguments[0] if arguments else "--help"
    validate_session_arguments(arguments)
    if operation == "connect":
        end_idle_workers(configuration, session)
        return connect(configuration, session, arguments[1:], start_worker, stop_worker)
    if unused_cleanup(session, operation):
        return 0
    return run_worker_operation(configuration, session, arguments, operation)


if __name__ == "__main__":
    try:
        sys.exit(
            main(ChromeDevtoolsConfiguration.read(Path(sys.argv[1])), sys.argv[2:])
        )
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"chrome-devtools: {error}", file=sys.stderr)
        sys.exit(1)
