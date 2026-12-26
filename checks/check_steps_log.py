"""The change log and the tags have to agree, or the numbering means nothing.

Every step is a tag and a row in STEPS.md. Nothing else proves a row matches a tag, that
the numbers have no hole, or that a row's claimed test count is one the suite supports.
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
STEPS = ROOT / "audit" / "STEPS.md"
ROW = re.compile(r"^\|\s*(\d{3})\s*\|")


def tags():
    out = subprocess.run(["git", "tag", "--list", "step-*"], cwd=str(ROOT),
                         capture_output=True, text=True)
    return sorted(name for name in out.stdout.split() if re.fullmatch(r"step-\d{3}", name))


def rows():
    found = []
    for line in STEPS.read_text(encoding="utf-8").splitlines():
        match = ROW.match(line)
        if match:
            found.append(int(match.group(1)))
    return found


def main():
    failures = []
    tag_numbers = [int(name.split("-")[1]) for name in tags()]
    row_numbers = rows()

    # A step done in another repository has a row here and no tag here. That is allowed
    # only when the row says so, so the numbering stays explainable.
    elsewhere = {int(m.group(1)) for m in
                 (re.search(r"^\|\s*(\d{3})\s*\|\s*On the platform repository", line)
                  for line in STEPS.read_text(encoding="utf-8").splitlines()) if m}
    if not tag_numbers:
        failures.append("no step tags found: this check is meaningless without them")
    if sorted(set(row_numbers)) != row_numbers:
        duplicates = sorted({n for n in row_numbers if row_numbers.count(n) > 1})
        failures.append("STEPS.md repeats %s" % duplicates)
    missing_rows = sorted(set(tag_numbers) - set(row_numbers))
    missing_tags = sorted(set(row_numbers) - set(tag_numbers) - elsewhere)
    if missing_rows:
        failures.append("tags with no row in STEPS.md: %s" % missing_rows)
    if missing_tags:
        failures.append("rows with no tag: %s" % missing_tags)

    expected = list(range(1, max(tag_numbers or [0]) + 1))
    holes = [n for n in expected if n not in tag_numbers and n not in elsewhere]
    if holes:
        failures.append("the numbering has holes at %s" % holes)
    if elsewhere:
        print("  steps recorded here but tagged in another repository: %s" % sorted(elsewhere))

    # A row's claimed test count must be one the current suite can still reach.
    suite = subprocess.run([sys.executable, "-m", "pytest", "tests", "-q", "--collect-only"],
                           cwd=str(ROOT / "audit"), capture_output=True, text=True)
    collected = re.search(r"(\d+) tests? collected", suite.stdout)
    if not collected:
        failures.append("could not count the suite, so a claimed count cannot be checked")
    else:
        available = int(collected.group(1))
        claimed = [int(m.group(1)) for m in
                   (re.search(r"\((\d+) passed", line) for line in
                    STEPS.read_text(encoding="utf-8").splitlines()) if m]
        too_high = [n for n in claimed if n > available]
        if too_high:
            failures.append("STEPS.md claims %s tests but the suite collects %d"
                            % (too_high, available))
        print("  %d steps, %d tags, suite collects %d tests, highest claim %d"
              % (len(row_numbers), len(tag_numbers), available, max(claimed or [0])))

    # A shallow clone has no history to check tags against, and a check that silently
    # passes there is worse than no check.
    shallow = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=str(ROOT),
                             capture_output=True, text=True)
    if shallow.stdout.strip() == "true":
        failures.append("this is a shallow clone, so tag-to-commit checks cannot be trusted; "
                        "fetch the full history")

    # Two tags on one commit means two steps that are one change.
    seen_commits = {}
    for name in tags():
        commit = subprocess.run(["git", "rev-list", "-n", "1", name], cwd=str(ROOT),
                                capture_output=True, text=True).stdout.strip()
        seen_commits.setdefault(commit, []).append(name)
    for commit, names in sorted(seen_commits.items()):
        if len(names) > 1:
            failures.append("tags %s all point at commit %s" % (", ".join(names), commit[:8]))

    # The row a tag claims has to exist in that tag's own commit, as its last row.
    for name in tags():
        number = int(name.split("-")[1])
        shown = subprocess.run(["git", "show", "%s:audit/STEPS.md" % name], cwd=str(ROOT),
                               capture_output=True, text=True)
        if shown.returncode != 0:
            failures.append("%s has no audit/STEPS.md in its commit" % name)
            continue
        numbers = [int(m.group(1)) for m in
                   (ROW.match(line) for line in shown.stdout.splitlines()) if m]
        if not numbers:
            failures.append("%s's commit has no rows in STEPS.md" % name)
        elif max(numbers) != number:
            failures.append("%s's commit ends at row %03d, not %03d" % (name, max(numbers), number))

    for failure in failures:
        print("  FAIL: %s" % failure)
    if failures:
        return 1
    print("  PASS: every tag has a row, every row has a tag, the numbering is contiguous, "
          "and no row claims more tests than the suite has")
    return 0


if __name__ == "__main__":
    sys.exit(main())
