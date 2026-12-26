"""Check 7: do the documents agree with the files they describe?

A repository whose README states a page count the PDF does not have is the first
thing a reviewer checks and the last thing anyone remembers to update. This
check makes the claim and the file fail together.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def pdf_pages(path):
    data = Path(path).read_bytes()
    return len(re.findall(rb"/Type\s*/Page[^s]", data))


def stated_pages(readme_text):
    match = re.search(r"v(\d+\.\d+),\s*(\d+)\s+pages", readme_text)
    if not match:
        return None, None
    return match.group(1), int(match.group(2))


def latest_version(changelog_text):
    versions = re.findall(r"v(\d+\.\d+)", changelog_text)
    if not versions:
        return None
    return max(versions, key=lambda v: tuple(int(p) for p in v.split(".")))


def main():
    readme = (ROOT / "README.md").read_text()
    changelog = (ROOT / "versions" / "CHANGELOG.md").read_text()
    pdf = ROOT / "report" / "report.pdf"

    version, stated = stated_pages(readme)
    actual = pdf_pages(pdf)
    newest = latest_version(changelog)
    summary_pages = pdf_pages(ROOT / "summary" / "summary.pdf")

    print("Documents vs files")
    print("  report/report.pdf          %d pages" % actual)
    print("  README states              v%s, %s pages" % (version, stated))
    print("  versions/CHANGELOG newest  v%s" % newest)
    print("  summary/summary.pdf        %d page(s)" % summary_pages)

    problems = []
    if version is None:
        problems.append("README does not state a version and page count for report/report.pdf")
    elif version != newest:
        problems.append("README says v%s, the changelog's newest entry is v%s" % (version, newest))
    if stated is not None and stated != actual:
        problems.append("README says %s pages, the PDF has %d" % (stated, actual))
    if "one-page summary" in readme and summary_pages != 1:
        problems.append("README calls summary/summary.pdf a one-page summary, it has %d pages" % summary_pages)

    if problems:
        print("  FAIL")
        for problem in problems:
            print("    - %s" % problem)
        return 1
    print("  PASS: every stated page count and version matches the file")
    return 0


if __name__ == "__main__":
    sys.exit(main())
