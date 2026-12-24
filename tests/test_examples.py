"""The scripts in examples/ run offline and print what the README says they print."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from halvorai_ingest.validate import validate_event

ROOT = Path(__file__).resolve().parent.parent

# Runs a script with every outgoing connection refused, so an example cannot quietly need the network.
OFFLINE = """
import runpy, socket, sys
def refuse(*args, **kwargs):
    raise RuntimeError("an example tried to use the network")
socket.socket.connect = refuse
socket.getaddrinfo = refuse
runpy.run_path(sys.argv[1], run_name="__main__")
"""


def run(name: str) -> tuple[str, Any]:
    done = subprocess.run(
        [sys.executable, "-c", OFFLINE, str(ROOT / "examples" / name)],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    return done.stdout, json.loads(done.stdout)


def test_offline_quickstart_prints_one_signed_envelope() -> None:
    out, envelopes = run("offline_quickstart.py")
    assert len(envelopes) == 1
    assert envelopes[0]["sig"]
    assert validate_event(envelopes[0]["event"]) == []
    assert "Book a return flight" not in out


def test_offline_quickstart_is_the_readme_snippet() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    snippet = re.search(r"## Record events offline.*?```python\n(.*?)```", readme, re.DOTALL)
    assert snippet is not None
    assert (ROOT / "examples" / "offline_quickstart.py").read_text(encoding="utf-8") == snippet.group(1)


def test_x402_offline_prints_the_whole_payment() -> None:
    _, events = run("x402_offline.py")
    requested, authorized, settled = events
    assert [e["type"] for e in events] == ["payment.requested", "payment.authorized", "payment.settled"]
    for event in events:
        assert validate_event(event) == []
        assert event["agent"]["id"] == "agt_research_07"
        assert event["instruction"]["id"] == "task_5521"
    assert authorized["related"]["previous_event_id"] == requested["id"]
    assert settled["payment"]["payment_id"] == authorized["payment"]["payment_id"]
