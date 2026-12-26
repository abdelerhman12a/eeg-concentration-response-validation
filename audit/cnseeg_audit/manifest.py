"""Provenance for one audit run.

The manifest is the difference between a result and a claim: it records what
code produced the numbers, from which inputs, with which parameters, and hashes
of both, so a reviewer can re-run the same thing and compare.
"""
from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def git_commit(root=None):
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(root) if root else None,
            capture_output=True, text=True, timeout=10,
        )
        return out.stdout.strip() if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def build(run_id, argv, config, inputs=(), outputs=(), root=None, extra=None):
    """Assemble a manifest dict. Inputs and outputs are paths."""
    manifest = {
        "run_id": run_id,
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "argv": list(argv),
        "config": config,
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "executable": sys.executable,
        },
        "code": {"git_commit": git_commit(root)},
        "inputs": [{"path": str(p), "sha256": sha256_file(p)} for p in inputs if Path(p).exists()],
        "outputs": [{"path": str(p), "sha256": sha256_file(p)} for p in outputs if Path(p).exists()],
    }
    if extra:
        manifest.update(extra)
    return manifest


def write(manifest, path):
    Path(path).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return path
