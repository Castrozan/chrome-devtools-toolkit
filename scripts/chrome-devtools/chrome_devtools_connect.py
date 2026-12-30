import argparse
import signal
import subprocess
import time
from contextlib import ExitStack, contextmanager

from chrome_devtools_request import remaining_time, request_pages, start_consent_helper


def arguments_for_connection(arguments):
    parser = argparse.ArgumentParser(
        prog="chrome-devtools connect",
        description="Connect to Chrome Global and accept its Allow prompt.",
    )
    parser.add_argument("--timeout", type=int, default=20, choices=range(3, 31))
    return parser.parse_args(arguments)


def interrupted(signum, frame):
    raise InterruptedError("Connection attempt cancelled")


@contextmanager
def cancellable():
    previous = {
        value: signal.signal(value, interrupted)
        for value in (signal.SIGTERM, signal.SIGINT)
    }
    try:
        yield
    finally:
        for value, handler in previous.items():
            signal.signal(value, handler)


def connection_helper(configuration, session, was_running, deadline, stack):
    if was_running or session.mode() == "headless":
        return None
    return start_consent_helper(configuration, deadline, stack)


def ensure_connection_worker(configuration, session, deadline, start_worker):
    if session.running():
        return
    result = start_worker(
        configuration, session, session.mode(), timeout=remaining_time(deadline)
    )
    if result:
        raise RuntimeError("Chrome worker failed to start")


def cleanup_failed_request(configuration, session, request_started, stop_worker):
    if not request_started:
        return
    try:
        result = stop_worker(configuration, session, timeout=5)
        if result:
            raise RuntimeError(f"Worker stop exited with status {result}")
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(
            f"Owned worker cleanup failed: {error}; run chrome-devtools stop",
            flush=True,
        )


def attempt_connection(configuration, session, deadline, start_worker, stop_worker):
    was_running = session.running()
    request_started = False
    try:
        with ExitStack() as stack:
            helper = connection_helper(
                configuration, session, was_running, deadline, stack
            )
            request_started = True
            ensure_connection_worker(configuration, session, deadline, start_worker)
            return request_pages(configuration, session, deadline, helper, stack)
    except BaseException:
        cleanup_failed_request(configuration, session, request_started, stop_worker)
        raise


def connect(configuration, session, arguments, start_worker, stop_worker):
    options = arguments_for_connection(arguments)
    deadline = time.monotonic() + options.timeout
    with session.connection_locked(), session.locked(), cancellable():
        may_have_dropped = session.running() and session.mode() == "attached"
        if may_have_dropped:
            session.require_current_worker(configuration.upstream_executable)
        attempt = (configuration, session, deadline, start_worker, stop_worker)
        try:
            return attempt_connection(*attempt)
        except RuntimeError:
            if not may_have_dropped:
                raise
        return attempt_connection(*attempt)
