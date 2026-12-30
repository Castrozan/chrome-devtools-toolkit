import argparse
import fcntl
import os
import signal
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path


START_SECONDS = 20
START_CHECK_SECONDS = 0.02
CLIENT_CHECK_SECONDS = 5
UNUSED_SECONDS = 60
EXIT_SECONDS = 10

BROWSER_ARGUMENTS = [
    "--headless=new",
    "--remote-debugging-port=0",
    "--no-first-run",
    "--no-default-browser-check",
    "--password-store=basic",
    "--use-mock-keychain",
    "--disable-extensions",
    "--disable-sync",
    "--disable-default-apps",
    "--disable-component-update",
    "--disable-background-networking",
    "--disable-crash-reporter",
    "--disable-search-engine-choice-screen",
    "--hide-crash-restore-bubble",
    "--hide-scrollbars",
    "--mute-audio",
    "--log-level=3",
    "--force-color-profile=srgb",
    "--screen-info={3840x2160}",
    "--blink-settings=primaryHoverType=2,availableHoverTypes=2,"
    "primaryPointerType=4,availablePointerTypes=4",
]


def alive(process_identifier):
    try:
        os.kill(process_identifier, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class HiddenBrowser:
    def __init__(self, executable, profile, state):
        self.executable = executable
        self.profile = Path(profile)
        self.state = Path(state)
        self.clients = self.state / "clients"

    @classmethod
    def in_home(cls, executable, home):
        state_home = Path(os.environ.get("XDG_STATE_HOME", Path(home) / ".local/state"))
        return cls(
            executable,
            Path(home) / ".config/chrome-devtools-headless",
            state_home / "hidden-browser",
        )

    @property
    def address_file(self):
        return self.profile / "DevToolsActivePort"

    @contextmanager
    def locked(self):
        self.clients.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (self.state / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def address(self):
        try:
            port, path = self.address_file.read_text().split("\n")[:2]
            socket.create_connection(("127.0.0.1", int(port)), timeout=1).close()
        except (OSError, ValueError):
            return None
        return f"ws://127.0.0.1:{port}{path}"

    def register(self, process_identifier):
        self.clients.mkdir(mode=0o700, parents=True, exist_ok=True)
        (self.clients / str(process_identifier)).touch()

    def lease(self, process_identifier):
        with self.locked():
            self.register(process_identifier)
            return self.address() or self.start()

    def start(self):
        self.address_file.unlink(missing_ok=True)
        with (self.state / "browser.log").open("w") as log:
            keeper = subprocess.Popen(
                [
                    sys.executable,
                    __file__,
                    "keep",
                    self.executable,
                    str(self.profile),
                    str(self.state),
                ],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                start_new_session=True,
            )
        deadline = time.monotonic() + START_SECONDS
        while not (address := self.address()):
            if keeper.poll() is not None or time.monotonic() >= deadline:
                raise RuntimeError(
                    f"The hidden browser did not start; read {self.state}/browser.log"
                )
            time.sleep(START_CHECK_SECONDS)
        return address

    def has_clients(self):
        for client in self.clients.iterdir():
            if alive(int(client.name)):
                return True
            client.unlink(missing_ok=True)
        return False

    def keep(self):
        self.profile.mkdir(mode=0o700, parents=True, exist_ok=True)
        browser = subprocess.Popen(
            [
                self.executable,
                *BROWSER_ARGUMENTS,
                f"--user-data-dir={self.profile}",
                "about:blank",
            ]
        )
        signal.signal(signal.SIGTERM, lambda number, frame: browser.terminate())
        used_at = time.monotonic()
        while browser.poll() is None:
            if self.has_clients():
                used_at = time.monotonic()
            elif time.monotonic() - used_at >= UNUSED_SECONDS:
                with self.locked():
                    if not self.has_clients():
                        self.quit(browser)
                        return
            try:
                browser.wait(timeout=CLIENT_CHECK_SECONDS)
            except subprocess.TimeoutExpired:
                continue

    def quit(self, browser):
        self.address_file.unlink(missing_ok=True)
        browser.terminate()
        try:
            browser.wait(timeout=EXIT_SECONDS)
        except subprocess.TimeoutExpired:
            browser.kill()
            browser.wait()


def main(arguments):
    parser = argparse.ArgumentParser(
        prog="hidden-browser",
        description="Share one hidden browser between every agent on this machine.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    lease = commands.add_parser(
        "lease", help="print the browser's address and keep it open while PID lives"
    )
    lease.add_argument("pid", type=int)
    keep = commands.add_parser("keep")
    for name in ("executable", "profile", "state"):
        keep.add_argument(name)
    options = parser.parse_args(arguments)
    if options.command == "keep":
        HiddenBrowser(options.executable, options.profile, options.state).keep()
    else:
        browser = HiddenBrowser.in_home(
            os.environ["HIDDEN_BROWSER_EXECUTABLE"], Path.home()
        )
        print(browser.lease(options.pid))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, RuntimeError) as error:
        sys.exit(f"hidden-browser: {error}")
