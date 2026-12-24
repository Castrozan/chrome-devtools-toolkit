import json
import os
import shlex
import subprocess
from pathlib import Path

from chrome_consent_token import issue_token, redeem_token


def run_tool(configuration, name, *arguments):
    return subprocess.run(
        [configuration[name], *arguments],
        check=True,
        capture_output=True,
        text=True,
        timeout=2,
    ).stdout


def browser_process_arguments(directory):
    arguments = (
        directory.joinpath("cmdline").read_bytes().decode().strip("\0").split("\0")
    )
    if len(arguments) == 1:
        arguments = shlex.split(arguments[0])
    return arguments


def native_chrome_executable(directory, executable, package_directory):
    return (
        directory.stat().st_uid == os.getuid()
        and executable.is_relative_to(Path(package_directory))
        and executable.name == "chrome"
    )


def visible_browser_window(target):
    return not any(
        target.get(name) for name in ("fullscreen", "fullscreenClient", "hidden")
    )


def chrome_identity(process_identifier, profile_directory, package_directory):
    directory = Path("/proc") / str(process_identifier)
    arguments = browser_process_arguments(directory)
    executable = directory.joinpath("exe").resolve(strict=True)
    if not native_chrome_executable(directory, executable, package_directory):
        raise RuntimeError("Target is not the native Chrome browser process")
    if f"--user-data-dir={profile_directory}" not in arguments:
        raise RuntimeError("Target does not own the managed Chrome Global profile")
    if any(
        argument.startswith(("--type=", "--app=", "--kiosk", "--headless"))
        for argument in arguments
    ):
        raise RuntimeError("Target is not a regular visible Chrome browser")
    return directory.joinpath("stat").read_text().rsplit(")", 1)[1].split()[19]


def current_target(configuration):
    clients = json.loads(run_tool(configuration, "hyprctl", "-j", "clients"))
    targets = [
        client
        for client in clients
        if client.get("class") == "chrome-global" and client.get("mapped")
    ]
    if len(targets) != 1:
        raise RuntimeError(
            "Expected exactly one managed Chrome window; refusing ambiguous targeting"
        )
    target = targets[0]
    if not visible_browser_window(target):
        raise RuntimeError("Chrome window must be visible and outside fullscreen")
    target["process_start"] = chrome_identity(
        target["pid"],
        configuration["profileDirectory"],
        configuration["chromePackageDirectory"],
    )
    return target


def target_signature(target):
    return {
        key: target[key] for key in ("address", "pid", "process_start", "at", "size")
    }


def prepare(configuration, directory):
    issue_token(directory, target_signature(current_target(configuration)))


def consume_token(configuration, directory, token):
    prepared = redeem_token(directory, token)
    target = current_target(configuration)
    if target_signature(target) != prepared:
        raise RuntimeError("Chrome process or window changed after preparation")
    return target


def focused_window(configuration):
    return json.loads(run_tool(configuration, "hyprctl", "-j", "activewindow")).get(
        "address"
    )


def cursor_position(configuration):
    position = json.loads(run_tool(configuration, "hyprctl", "-j", "cursorpos"))
    return position["x"], position["y"]


def focus_window(configuration, address):
    run_tool(configuration, "hyprctl", "dispatch", "focuswindow", f"address:{address}")


def move_cursor(configuration, position):
    run_tool(
        configuration,
        "hyprctl",
        "dispatch",
        "movecursor",
        *(str(value) for value in position),
    )
