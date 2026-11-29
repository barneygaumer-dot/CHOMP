"""CHOMP automatic configuration versioning."""

import re
from pathlib import Path
from datetime import datetime, timezone

SUFFIX = ".chomp.json"

VERSION_PATTERN = re.compile(
    r"^(?P<base>.+)_v(?P<version>\d+)_"
    r"\d{8}T\d{6}Z$"
)


def configuration_base(path):

    name = Path(path).name

    if name.endswith(SUFFIX):
        name = name[:-len(SUFFIX)]

    elif name.endswith(".json"):
        name = name[:-5]

    match = VERSION_PATTERN.fullmatch(name)

    if match:
        return match.group("base")

    return name


def next_version(path):

    path = Path(path).resolve()
    parent = path.parent
    base = configuration_base(path)

    if not base or base in (".", ".."):
        raise ValueError("Invalid configuration name")

    versions = []

    for existing in parent.iterdir():

        if not existing.name.endswith(SUFFIX):
            continue

        stem = existing.name[:-len(SUFFIX)]

        match = VERSION_PATTERN.fullmatch(stem)

        if match and match.group("base") == base:

            versions.append(
                int(match.group("version"))
            )

    revision = max(versions, default=0) + 1

    stamp = datetime.now(timezone.utc).strftime(
        "%Y%m%dT%H%M%SZ"
    )

    filename = (
        f"{base}_v{revision:03d}_{stamp}{SUFFIX}"
    )

    return parent / filename, revision
