# test-crosslisting.py — check that a student's section is read in every known form
# Usage: uv run --with openpyxl python3 test-crosslisting.py
# Uses a temporary class list with invented names, never the real folder.
import csv
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import courseadmin

folder = Path(tempfile.mkdtemp())
number = courseadmin.COURSE_NUMBER
failures = 0


def check(label, got, want):
    global failures
    good = got == want
    failures += not good
    print(f"{'ok  ' if good else 'FAIL'} {label}: {got!r}")


def read(names):
    """Write a class list of these names, read it back -> (rows, warnings given)."""
    path = folder / "list.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Student Name", "Student ID", "Email"])
        for count, name in enumerate(names):
            writer.writerow([name, str(8000000 + count), ""])
    before = len(courseadmin.report_warnings)
    rows = list(courseadmin.read_class_list(path, "FR13A"))
    return rows, courseadmin.report_warnings[before:]


# The forms the registrar has used, with and without a drop on either side.
rows, warnings = read([
    "Alpha, Ann",
    f"Beta, Bo cross-listed as MATH*{number}*FR14A",
    f"Gamma, Gil cross-listed as MATH*{number}-FR15A",
    f"Delta, Dee (Dropped 2026-10-20) cross-listed as MATH*{number}-FR16A",
    f"Epsilon, Eve cross-listed as MATH*{number}-FR17A (Dropped 2026-10-20)",
])
check("sections", [r["section"] for r in rows], ["FR13A", "FR14A", "FR15A", "FR16A", "FR17A"])
check("names", [r["name"] for r in rows],
      ["Alpha, Ann", "Beta, Bo", "Gamma, Gil", "Delta, Dee", "Epsilon, Eve"])
check("no warning", warnings, [])

# A form nobody has seen yet: one warning for the file, giving the count.
rows, warnings = read([
    "Mathews, Mo",
    f"Beta, Bo cross-listed as MATH*{number}/FR14A",
    f"Gamma, Gil cross-listed as MATH*{number}/FR15A",
])
check("unknown form falls back", [r["section"] for r in rows], ["FR13A"] * 3)
check("one warning", len(warnings), 1)
check("it gives the count", "2 students" in warnings[0] if warnings else None, True)
print(f"FAILURES: {failures}")
