import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/chrome-devtools"))

import chrome_consent_macos_helper as helper


CHROME = {"pid": 123, "process_start": "Wed Dec 23 18:59:49 2026"}


class Chrome:
    def __init__(self, process_identifier):
        assert process_identifier == CHROME["pid"]

    def open(self):
        return ["window"]


@pytest.fixture
def attempt(monkeypatch):
    monkeypatch.setattr(helper, "current_target", lambda configuration: CHROME)

    def run(accept_error=None):
        operations = []

        def accept(chrome, seconds):
            operations.append("accept")
            if accept_error:
                raise RuntimeError(accept_error)

        monkeypatch.setattr(
            helper,
            "dialog",
            SimpleNamespace(
                ChromeWindows=Chrome,
                accept=accept,
                cancel_every_dialog=lambda chrome: operations.append("cancel"),
                close_notice=lambda chrome: operations.append("close-notice"),
            ),
        )
        try:
            helper.watch({}, 1)
        except RuntimeError as error:
            return operations, str(error)
        return operations, None

    return run


def test_clears_older_dialogs_then_accepts_its_own(attempt):
    assert attempt() == (["cancel", "accept", "close-notice"], None)


def test_cancels_its_own_dialog_when_the_attempt_fails(attempt):
    assert attempt(accept_error="no Allow button") == (
        ["cancel", "accept", "cancel"],
        "no Allow button",
    )
