import json
import os
import subprocess


def join_running_desktop(configuration):
    listed = subprocess.run(
        [configuration["hyprctl"], "instances", "-j"],
        check=True,
        capture_output=True,
        text=True,
        timeout=2,
    )
    desktops = json.loads(listed.stdout or "[]")
    if not desktops:
        raise RuntimeError("No desktop is running, so Chrome's prompt cannot be approved")
    inherited = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    desktop = next(
        (found for found in desktops if found["instance"] == inherited),
        max(desktops, key=lambda found: found["time"]),
    )
    os.environ["HYPRLAND_INSTANCE_SIGNATURE"] = desktop["instance"]
    os.environ["WAYLAND_DISPLAY"] = desktop["wl_socket"]
