"""Validate literal GHCR digest pins and list changed service releases."""

import re
import sys
from pathlib import Path

SERVICES = ("identity", "fleet", "booking", "payments", "media", "web")
PIN = re.compile(r"ghcr\.io/[a-z0-9_.-]+/[a-z0-9_.-]+@sha256:[0-9a-f]{64}")


def read(path):
    result = {}
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        expected = {name.upper() + "_IMAGE": name for name in SERVICES}
        if separator != "=" or key not in expected or key in result or not PIN.fullmatch(value):
            raise ValueError(f"Invalid digest pin for {key}")
        result[key] = value
    return {name: result.get(name.upper() + "_IMAGE") for name in SERVICES}


if __name__ == "__main__":
    command, current, *previous = sys.argv[1:]
    now = read(current)
    if command == "configured":
        print("true" if all(now.values()) else "false")
    elif command == "changed":
        if not all(now.values()):
            raise SystemExit("Release requires six pinned images")
        prior = read(previous[0]) if previous else {}
        print("\n".join(name for name in SERVICES if now[name] != prior.get(name)))
    else:
        raise SystemExit("Use configured or changed")
