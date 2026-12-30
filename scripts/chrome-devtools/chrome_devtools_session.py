from __future__ import annotations

import fcntl
import hashlib
import json
import os
import time
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path


def agent_scope():
    for variable in ("HERDR_PANE_ID", "REX_BLOCK", "CODEX_THREAD_ID"):
        if value := os.environ.get(variable):
            return f"{variable}:{value}"
    return None


class WorkerBusyError(RuntimeError):
    pass


@dataclass(frozen=True)
class ChromeDevtoolsSession:
    identifier: str
    directory: Path
    automatic_cleanup: bool

    @classmethod
    def current(cls, home_directory):
        scope = agent_scope()
        identifier = hashlib.sha256(
            (scope or f"manual:{os.getuid()}").encode()
        ).hexdigest()[:32]
        state_home = Path(
            os.environ.get("XDG_STATE_HOME", str(home_directory / ".local/state"))
        )
        return cls(
            identifier,
            state_home / "chrome-devtools-cli/sessions",
            scope is not None,
        )

    @property
    def state_file(self):
        return self.directory / f"{self.identifier}.json"

    @property
    def pid_file(self):
        name = f"chrome-devtools-mcp-{self.identifier}"
        if runtime_directory := os.environ.get("XDG_RUNTIME_DIR"):
            return Path(runtime_directory) / name / "daemon.pid"
        return Path("/tmp") / f"{name}-{os.getuid()}" / "daemon.pid"

    def process_identifier(self):
        return int(self.pid_file.read_text())

    def running(self):
        try:
            process_identifier = self.process_identifier()
            if process_identifier <= 0:
                return False
            os.kill(process_identifier, 0)
        except (OSError, ValueError):
            return False
        return True

    def other_attached_sessions(self):
        others = (
            replace(self, identifier=state_file.stem)
            for state_file in self.directory.glob("*.json")
            if state_file.stem != self.identifier
        )
        return [
            other for other in others if other.mode() == "attached" and other.running()
        ]

    def mode(self):
        try:
            mode = json.loads(self.state_file.read_text()).get("mode")
        except (OSError, ValueError, AttributeError):
            return "attached"
        return mode if mode in ("attached", "headless") else "attached"

    def require_current_worker(self, upstream_executable):
        if self.mode() == "headless":
            return
        try:
            recorded = json.loads(self.state_file.read_text()).get("upstreamExecutable")
        except (OSError, ValueError, AttributeError):
            recorded = None
        if recorded != upstream_executable:
            raise RuntimeError(
                "Refusing to reuse an older attached worker; its owner must stop it "
                "and run connect for a new connection"
            )

    def record_mode(self, mode, upstream_executable=None):
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary_file = self.state_file.with_suffix(".tmp")
        temporary_file.write_text(
            json.dumps({"mode": mode, "upstreamExecutable": upstream_executable})
        )
        temporary_file.replace(self.state_file)

    def clear(self):
        self.state_file.unlink(missing_ok=True)

    def touch(self):
        try:
            os.utime(self.state_file)
        except OSError:
            pass

    def idle_seconds(self):
        try:
            return time.time() - self.state_file.stat().st_mtime
        except OSError:
            return float("inf")

    @contextmanager
    def locked(self):
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (self.directory / f"{self.identifier}.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise WorkerBusyError("This Chrome DevTools worker is busy") from None
            os.set_inheritable(lock.fileno(), True)
            yield

    @contextmanager
    def connection_locked(self):
        if self.mode() == "headless":
            yield
            return
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (self.directory.parent / "attached.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError(
                    "Another Chrome connection is awaiting consent; retry after it finishes"
                ) from None
            yield
