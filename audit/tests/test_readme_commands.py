"""Execute the commands the example README gives, verbatim.

Round 6 of the council asked for this: a test that restates a README in its own
words lets the README drift. This one reads the fenced command blocks out of the
file, rewrites only the paths, and runs them as written.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "examples" / "README.md"


def command_blocks(text):
    """Every fenced block, with backslash continuations joined."""
    blocks = []
    for block in re.findall(r"```[a-z]*\n(.*?)```", text, flags=re.S):
        lines = block.rstrip("\n").splitlines()
        joined, current = [], ""
        for line in lines:
            if line.rstrip().endswith("\\"):
                current += line.rstrip()[:-1].strip() + " "
            else:
                joined.append((current + line).strip())
                current = ""
        if current:
            joined.append(current.strip())
        blocks.append(joined)
    return blocks


def audit_commands(text):
    return [cmd for block in command_blocks(text) for cmd in block if cmd.startswith("cnseeg-audit")]


def run_command(command, cwd):
    argv = [sys.executable, "-m", "cnseeg_audit.cli"] + command.split()[1:]
    return subprocess.run(argv, cwd=str(cwd), capture_output=True, text=True)


def test_the_readme_contains_the_commands_we_think_it_does():
    commands = audit_commands(README.read_text())
    assert any("example" in c for c in commands), commands
    assert sum(" run " in c for c in commands) == 2, commands


def test_every_documented_command_runs_and_matches_its_stated_outcome(tmp_path):
    text = README.read_text()
    commands = [c.replace("examples/customer", str(tmp_path / "customer"))
                 .replace("runs/customer", str(tmp_path / "runs_customer"))
                 .replace("runs/inverted", str(tmp_path / "runs_inverted"))
                for c in audit_commands(text)]

    outcomes = []
    for command in commands:
        proc = run_command(command, ROOT)
        outcomes.append((command, proc))

    generate = [p for c, p in outcomes if " example " in c]
    assert generate and generate[0].returncode == 0, generate[0].stderr

    good = [p for c, p in outcomes if "predictions.csv" in c and "inverted" not in c]
    bad = [p for c, p in outcomes if "predictions_inverted.csv" in c]
    assert good and good[0].returncode == 0, good[0].stdout + good[0].stderr
    assert bad and bad[0].returncode != 0, "the README promises this run fails"

    result = json.loads((tmp_path / "runs_customer" / "gates.json").read_text())
    assert result["summary"]["failed"] == 0
    assert result["synthetic_only"] is True

    inverted = json.loads((tmp_path / "runs_inverted" / "gates.json").read_text())
    assert inverted["gates"]["amplitude_sign"]["status"] == "fail"
