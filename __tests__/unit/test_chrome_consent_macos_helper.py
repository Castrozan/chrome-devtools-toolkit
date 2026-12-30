import sys
from pathlib import Path

import pytest


sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/chrome-devtools"))

import chrome_consent_macos_helper as helper


CHROME = {"pid": 123, "process_start": "Wed Dec 23 18:59:49 2026"}


@pytest.fixture
def attempt(monkeypatch):
    monkeypatch.setattr(helper, "current_target", lambda configuration: CHROME)

    def run(open_dialogs=0, accept_error=None):
        operations = []

        def control(target, operation, seconds=0):
            operations.append(operation)
            if operation == "accept" and accept_error:
                raise RuntimeError(accept_error)
            return {"windows": 1, "dialogs": open_dialogs}

        monkeypatch.setattr(helper, "control_dialog", control)
        try:
            helper.watch({}, 1)
        except RuntimeError as error:
            return operations, str(error)
        return operations, None

    return run


def test_accepts_the_dialog_of_its_own_attempt(attempt):
    assert attempt() == (["inspect", "cancel", "accept", "close-notice"], None)


def test_cancels_a_dialog_that_predates_the_attempt(attempt):
    assert attempt(open_dialogs=1) == (["inspect", "cancel", "accept", "close-notice"], None)


def test_cancels_its_own_dialog_when_the_attempt_fails(attempt):
    assert attempt(accept_error="no Allow button") == (
        ["inspect", "cancel", "accept", "cancel"],
        "no Allow button",
    )
