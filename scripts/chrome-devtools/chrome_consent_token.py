import json
import os
import re
import secrets
import time


def issue_token(directory, target):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    for expired in directory.glob("consent-*.json"):
        if expired.stat().st_mtime < time.time() - 60:
            expired.unlink(missing_ok=True)
    token = secrets.token_hex(16)
    path = directory / f"consent-{token}.json"
    with open(
        path, "x", opener=lambda path, flags: os.open(path, flags, 0o600)
    ) as stream:
        json.dump({"target": target, "expires": time.time() + 60}, stream)
    print(
        json.dumps(
            {
                "token": token,
                "target": target,
                "expires_in_seconds": 60,
            }
        ),
        flush=True,
    )


def redeem_token(directory, token):
    if not re.fullmatch(r"[a-f0-9]{32}", token):
        raise ValueError("Invalid connection token")
    path = directory / f"consent-{token}.json"
    with path.open() as stream:
        record = json.load(stream)
    path.unlink()
    if not time.time() < record["expires"] <= time.time() + 60:
        raise RuntimeError("Connection token expired")
    return record["target"]
