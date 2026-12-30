import time

import chrome_consent_macos_accessibility as accessibility


DIALOG_TITLE = "Allow remote debugging?"
NOTICE_TEXT = "Chrome is being controlled by automated test software"
NOTICE_CONTAINER = "Infobar Container"
NOTICE_WAIT_SECONDS = 3
CHROME_ACTIVATION_WINDOW_SECONDS = 1
CANCEL_WAIT_SECONDS = 5
CLICK_GUARD_SECONDS = 0.55
POLL_INTERVAL_SECONDS = 0.01


class ChromeWindows:
    def __init__(self, process_identifier):
        self.process_identifier = process_identifier
        self.application = accessibility.application(process_identifier)
        self.user_process = None
        self.user_seen_at = 0

    def open(self):
        return accessibility.elements(self.application, "AXWindows")

    def dialogs(self):
        return [
            child
            for window in self.open()
            for child in accessibility.elements(window, "AXChildren")
            if accessibility.role(child) == "AXSheet"
            and accessibility.label(child) == DIALOG_TITLE
        ]

    def notices(self):
        return [
            notice
            for window in self.open()
            for part in accessibility.descendants(window)
            if accessibility.label(part) == NOTICE_CONTAINER
            for notice in accessibility.elements(part, "AXChildren")
            if any(
                NOTICE_TEXT
                in (accessibility.text(piece, "AXValue"), accessibility.label(piece))
                for piece in accessibility.descendants(notice)
            )
        ]

    def remember_user(self):
        front = accessibility.front_process()
        if front and front != self.process_identifier:
            self.user_process = front
            self.user_seen_at = time.monotonic()

    def return_focus(self):
        if (
            accessibility.front_process() == self.process_identifier
            and self.user_process
            and time.monotonic() - self.user_seen_at < CHROME_ACTIVATION_WINDOW_SECONDS
        ):
            accessibility.bring_forward(self.user_process)


def press_button(container, name):
    for part in accessibility.descendants(container):
        if (
            accessibility.role(part) == "AXButton"
            and accessibility.label(part) == name
        ):
            accessibility.press(part)
            return


def wait_until(deadline, condition, failure):
    while not condition():
        if time.monotonic() >= deadline:
            raise RuntimeError(failure)
        accessibility.let_events_arrive(POLL_INTERVAL_SECONDS)


def press_until_closed(chrome, remaining, name, deadline):
    pressed_at = time.monotonic()

    def closed():
        nonlocal pressed_at
        dialogs = chrome.dialogs()
        if len(dialogs) <= remaining:
            return True
        chrome.return_focus()
        if time.monotonic() - pressed_at >= CLICK_GUARD_SECONDS:
            press_button(dialogs[0], name)
            pressed_at = time.monotonic()
        return False

    wait_until(deadline, closed, f"The consent dialog did not close on {name}")


def accept(chrome, seconds):
    deadline = time.monotonic() + seconds

    def opened():
        dialogs = chrome.dialogs()
        if len(dialogs) > 1:
            raise RuntimeError("Several consent dialogs are open; refusing to choose")
        if not dialogs:
            chrome.remember_user()
        return dialogs

    wait_until(deadline, opened, "The consent dialog did not open in time")
    press_until_closed(chrome, 0, "Allow", deadline)
    chrome.return_focus()


def cancel_every_dialog(chrome):
    for remaining in reversed(range(len(chrome.dialogs()))):
        press_until_closed(
            chrome, remaining, "Cancel", time.monotonic() + CANCEL_WAIT_SECONDS
        )


def close_notice(chrome):
    deadline = time.monotonic() + NOTICE_WAIT_SECONDS
    wait_until(deadline, chrome.notices, "Chrome's automation notice did not appear")

    def closed():
        notices = chrome.notices()
        if notices:
            press_button(notices[0], "Close")
        return not notices

    wait_until(deadline, closed, "Chrome's automation notice did not close")
