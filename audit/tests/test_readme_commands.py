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


# --- step-030: the page's promises are parsed, not restated -----------------
#
# Round 7 of the council: a test that hardcodes the expected outcome recreates the
# copy it was meant to remove. The README states what it expects in prose next to
# each command, so the test reads those statements and holds the software to them.

def expected_outcomes(text):
    """Map each documented command to the outcome the page promises for it."""
    promised = {}
    blocks = re.findall(r"```bash\n(.*?)```(.*?)(?=```|\Z)", text, flags=re.S)
    for block, after in blocks:
        commands = [c.strip() for c in block.strip().splitlines() if c.strip().startswith("cnseeg-audit")]
        prose = " ".join(after.split())
        for command in commands:
            if "fails" in prose:
                match = re.search(r"`([a-z_]+)` fails", prose)
                promised[command] = {"exit_nonzero": True,
                                     "gate": match.group(1) if match else None,
                                     "gate_status": "fail"}
            elif "every gate PASS" in prose:
                promised[command] = {"exit_nonzero": False, "gate": None, "gate_status": "pass"}
    return promised


def test_the_page_promises_an_outcome_for_each_run_command():
    promised = expected_outcomes(README.read_text())
    runs = [c for c in promised if " run " in c]
    assert len(runs) == 2, promised
    statuses = sorted(p["gate_status"] for p in promised.values() if p["gate"])
    assert statuses == ["fail"], promised


def check_page(text, tmp_path):
    """Run a README and compare every outcome with what that README promised."""
    promised = expected_outcomes(text)
    problems = []

    # the page's first command produces the files the others consume
    for command in audit_commands(text):
        if " example " in command:
            concrete = command.replace("examples/customer", str(tmp_path / "customer"))
            run_command(concrete, ROOT)

    for command in audit_commands(text):
        if " run " in command and command not in promised:
            problems.append("%s: the page documents a run without stating what it should do (prose: %r)"
                            % (command, text[text.find(command) + len(command):][:120]))

    for command, promise in promised.items():
        concrete = (command.replace("examples/customer", str(tmp_path / "customer"))
                            .replace("runs/customer", str(tmp_path / "runs_customer"))
                            .replace("runs/inverted", str(tmp_path / "runs_inverted")))
        proc = run_command(concrete, ROOT)
        if promise["exit_nonzero"] and proc.returncode == 0:
            problems.append("%s: the page says it fails, it exited 0" % command)
        if not promise["exit_nonzero"] and proc.returncode != 0:
            problems.append("%s: the page says it passes, it exited %d" % (command, proc.returncode))
        if promise["gate"]:
            target = tmp_path / "runs_inverted" / "gates.json"
            if target.exists():
                actual = json.loads(target.read_text())["gates"][promise["gate"]]["status"]
                if actual != promise["gate_status"]:
                    problems.append("%s: the page promises %s %s, the run says %s"
                                    % (promise["gate"], promise["gate_status"], "", actual))
    return problems


def test_the_page_as_written_keeps_its_promises(tmp_path):
    assert check_page(README.read_text(), tmp_path) == []


def test_a_flipped_promise_is_caught(tmp_path):
    """The acceptance test round 7 asked for: change only the promise, not the code."""
    text = README.read_text().replace("`amplitude_sign` fails", "`amplitude_sign` passes")
    problems = check_page(text, tmp_path)
    assert problems, "flipping the promised gate status must fail the check"
    assert "amplitude_sign" in " ".join(problems)
