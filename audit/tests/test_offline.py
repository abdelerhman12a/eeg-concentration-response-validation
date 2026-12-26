"""The harness must run with no network at all.

A device company will not put clinical recordings through a tool that phones home,
and an air-gapped review machine has no route out. These tests prove the promise
rather than assert it in a README: the demo runs with sockets disabled, and no
module in the package imports a network client.
"""
import socket
import sys
from pathlib import Path

import pytest

from cnseeg_audit import gates, models, report, synthetic, vv40

ROOT = Path(__file__).resolve().parent.parent


def test_the_whole_pipeline_runs_with_sockets_disabled(tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the harness tried to open a socket")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)

    benchmark = synthetic.generate_benchmark(seed=42, n_cases=4, epochs=400)
    result = gates.run_all(benchmark[0.51], models.EmaxModel(ec50=1.8, hill=2.5, amp=6.0), benchmark=benchmark)
    matrix = vv40.build_matrix(result)
    paths = report.write_all(result, matrix, None, tmp_path)
    assert (tmp_path / "report.html").exists()
    assert set(paths) >= {"gates", "matrix", "markdown", "html"}


def test_no_module_imports_a_network_client():
    banned = ("import requests", "import urllib", "import http.client", "import socket", "from urllib")
    offenders = []
    for path in (ROOT / "cnseeg_audit").glob("*.py"):
        text = path.read_text()
        for needle in banned:
            if needle in text:
                offenders.append("%s: %s" % (path.name, needle))
    assert offenders == [], offenders


def test_the_only_third_party_import_is_numpy():
    allowed = {"numpy", "cnseeg_audit"}
    third_party = set()
    for path in (ROOT / "cnseeg_audit").glob("*.py"):
        for line in path.read_text().splitlines():
            line = line.strip()
            if line.startswith("import ") and not line.startswith("import sys"):
                module = line.split()[1].split(".")[0]
                if module not in allowed and module not in sys.stdlib_module_names:
                    third_party.add(module)
            elif line.startswith("from ") and " import " in line and not line.startswith("from ."):
                module = line.split()[1].split(".")[0]
                if module not in allowed and module not in sys.stdlib_module_names:
                    third_party.add(module)
    assert third_party <= {"numpy"}, third_party
