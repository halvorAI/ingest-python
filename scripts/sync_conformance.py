"""Keeps the copied ape-schema fixtures in step with https://github.com/halvorAI/ape-schema.

    python scripts/sync_conformance.py                  downloads them from ape-schema main
    python scripts/sync_conformance.py --check          only compares; exits 1 if any file differs
    python scripts/sync_conformance.py --ref <commit>   uses that commit, tag or branch

Standard library only. The test suite does not run it, so the tests stay offline.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.request import urlopen

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
FILES = {
    "events.json": "conformance/events.json",
    "jcs-vectors.json": "conformance/jcs-vectors.json",
    "sign-vector.json": "sign-vector.json",
}


def download(name: str, ref: str) -> bytes:
    url = f"https://raw.githubusercontent.com/halvorAI/ape-schema/{ref}/conformance/{name}"
    with urlopen(url, timeout=30) as response:
        data: bytes = response.read().replace(b"\r\n", b"\n")
    json.loads(data)
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare or refresh the copied ape-schema fixtures.")
    parser.add_argument("--check", action="store_true", help="only compare; exit 1 if any file differs")
    parser.add_argument("--ref", default="main", help="ape-schema commit, tag or branch (default: main)")
    args = parser.parse_args()

    # Download everything first, so a failed download never leaves half the files updated.
    upstream = {path: download(name, args.ref) for name, path in FILES.items()}

    different = 0
    for path, data in upstream.items():
        local = FIXTURES / path
        if local.read_bytes().replace(b"\r\n", b"\n") == data:
            print(f"{path}: up to date")
            continue
        different += 1
        if args.check:
            print(f"{path}: differs from ape-schema {args.ref}", file=sys.stderr)
        else:
            local.write_bytes(data)
            print(f"{path}: updated from ape-schema {args.ref}")
    if args.check and different:
        print("Run `python scripts/sync_conformance.py`, then the tests.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
