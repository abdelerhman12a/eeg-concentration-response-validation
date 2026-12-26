"""Round 35, continued: the package has to install and run outside its own source tree.

Claude's point was that every other test runs from the repository root, where the package is
importable whether or not it is installable. This one builds a wheel from a copy of the tree,
installs it into a throwaway environment, and runs the installed command from a directory
that has nothing to do with the repository.

The wheel is built with a generated setup.py when the local setuptools is too old to read
[project] in pyproject.toml (PEP 621 needs setuptools 61+). That is a limitation of an
offline sandbox, not of the package: with build isolation pip fetches the setuptools>=68 the
project declares.
"""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = ROOT / "pyproject.toml"


def declared_version():
    return re.search(r'(?m)^version\s*=\s*"([^"]+)"', PYPROJECT.read_text()).group(1)


def setuptools_can_read_pep621():
    try:
        import setuptools
    except ImportError:
        return False
    major, minor = (int(part) for part in setuptools.__version__.split(".")[:2])
    return (major, minor) >= (61, 0)


def test_the_metadata_names_the_package_and_its_command():
    text = PYPROJECT.read_text()
    assert 'name = "cnseeg-audit"' in text
    assert "[project.scripts]" in text
    assert "cnseeg-audit = " in text and "cnseeg_audit.cli:main" in text
    assert declared_version()


def test_the_cli_reports_the_version_the_metadata_declares():
    from cnseeg_audit import __version__

    assert __version__ == declared_version()
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "--version"],
                          capture_output=True, text=True, cwd=str(ROOT))
    assert declared_version() in proc.stdout


def test_the_wheel_installs_and_runs_outside_the_source_tree(tmp_path):
    work = tmp_path / "pkg"
    shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns(
        "build", "*.egg-info", "__pycache__", ".git", "runs", "examples"))
    if not setuptools_can_read_pep621():
        (work / "setup.py").write_text(
            "from setuptools import setup, find_packages\n"
            "setup(name='cnseeg-audit', version='%s', packages=find_packages(),\n"
            "      entry_points={'console_scripts': ['cnseeg-audit=cnseeg_audit.cli:main']},\n"
            "      install_requires=['numpy>=1.21'])\n" % declared_version())

    wheels = tmp_path / "wheels"
    built = subprocess.run([sys.executable, "-m", "pip", "wheel", str(work), "--no-deps",
                            "--no-build-isolation", "-w", str(wheels)],
                           capture_output=True, text=True)
    assert built.returncode == 0, built.stderr[-800:]
    wheel = next(wheels.glob("cnseeg_audit-*.whl"), None)
    assert wheel is not None, list(wheels.iterdir())

    environment = tmp_path / "venv"
    assert subprocess.run([sys.executable, "-m", "venv", "--system-site-packages",
                           str(environment)], capture_output=True).returncode == 0
    installed = subprocess.run([str(environment / "bin" / "pip"), "install", "--no-deps",
                                str(wheel)], capture_output=True, text=True)
    assert installed.returncode == 0, installed.stderr[-800:]

    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    version = subprocess.run([str(environment / "bin" / "cnseeg-audit"), "--version"],
                             capture_output=True, text=True, cwd=str(elsewhere))
    assert version.returncode == 0, version.stderr
    assert declared_version() in version.stdout

    demo = subprocess.run([str(environment / "bin" / "cnseeg-audit"), "demo",
                           "--out", str(elsewhere / "demo")],
                          capture_output=True, text=True, cwd=str(elsewhere))
    assert demo.returncode == 0, demo.stderr
    assert (elsewhere / "demo" / "gates.json").exists()
    summary = json.loads((elsewhere / "demo" / "gates.json").read_text())
    assert summary["summary"]["passed"] == summary["summary"]["gates"]
