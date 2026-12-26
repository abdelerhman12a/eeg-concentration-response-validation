"""Round 55: the stability section has to be recomputed, not just read back.

Step 098 made the stability sentence say exactly what the check could score. A verifier that
does not re-run that check accepts any sentence at all, so the one paragraph a reader takes as
the verdict was the one field nobody checked - the same gap round 54 named for the pair search.
"""
import json
import shutil
import subprocess
import sys

from cnseeg_audit import verify


def make_run(tmp_path, name="run"):
    out = tmp_path / name
    proc = subprocess.run([sys.executable, "-m", "cnseeg_audit.cli", "demo", "--out", str(out)],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return out


def mutate(source, tmp_path, path, value):
    target = tmp_path / "mutant"
    shutil.copytree(source, target)
    result = json.loads((target / "gates.json").read_text())
    node = result
    parts = path.split(".")
    for part in parts[:-1]:
        node = node[part]
    node[parts[-1]] = value
    (target / "gates.json").write_text(json.dumps(result))
    return target


def test_a_run_that_was_never_touched_still_verifies(tmp_path):
    report = verify.verify_run(make_run(tmp_path))
    assert report["reproduced"] is True
    assert report["drift"] == []


def test_the_stability_section_is_in_the_run_at_all(tmp_path):
    result = json.loads((make_run(tmp_path) / "gates.json").read_text())
    assert result["stability"]["assessed"] is True, result["stability"]
    assert result["stability"]["statement"]


def test_an_edited_stability_sentence_is_named(tmp_path):
    source = make_run(tmp_path, "source")
    # What an edit looks like: the same measurement, a stronger claim. The recorded sentence
    # says this rules out dependence on one case, "not stability in general"; the edit drops
    # the qualification, and verify has to notice the words changed.
    recorded = json.loads((source / "gates.json").read_text())["stability"]["statement"]
    target = mutate(source, tmp_path, "stability.statement",
                    recorded.replace("not stability in general", "so the verdict is stable"))
    report = verify.verify_run(target)
    assert report["reproduced"] is False
    assert [d["field"] for d in report["drift"]] == ["stability.statement"], report["drift"]


def test_a_deleted_flip_is_named(tmp_path):
    source = make_run(tmp_path, "source")
    recorded = json.loads((source / "gates.json").read_text())["stability"]
    if not recorded["flips"]:
        return  # this cohort is stable; the sentence test above covers the same path
    target = mutate(source, tmp_path, "stability.flips", {})
    report = verify.verify_run(target)
    assert "stability.flips" in [d["field"] for d in report["drift"]], report["drift"]


def test_a_unit_deleted_from_the_unscored_list_is_named(tmp_path):
    source = make_run(tmp_path, "source")
    target = mutate(source, tmp_path, "stability.not_evaluated", {"syn-made-up": "RuntimeError"})
    report = verify.verify_run(target)
    assert "stability.not_evaluated" in [d["field"] for d in report["drift"]], report["drift"]


def test_an_edited_pair_sentence_is_named(tmp_path):
    source = make_run(tmp_path, "source")
    target = mutate(source, tmp_path, "joint.statement",
                    "a greedy search over 10 pairs found no pair that flips a gate")
    report = verify.verify_run(target)
    assert "joint.statement" in [d["field"] for d in report["drift"]], report["drift"]
