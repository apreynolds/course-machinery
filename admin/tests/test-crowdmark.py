# test-crowdmark.py — check crowdmark-no-zero, with and without --one-of, on invented marks
# Usage: python3 test-crowdmark.py
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "crowdmark-no-zero"
folder = Path(tempfile.mkdtemp())
(folder / "exam.csv").write_text("""Crowdmark ID,Name,Q1,Q8,Q9,Q10,Q11
101,Fine Ann,0,5,0,0,4
102,First Bo,0,5,2,0,4
103,Second Cy,3,0,6,1,0.5
104,Both Di,3,1,2,3,4
105,Zeros Ed,3,0,0,0.0,0
106,Blank Flo,3,5,,0,4
107,Absent Gus,,,,,
""")
failures = 0


def check(label, got, want):
    global failures
    good = got == want
    failures += not good
    print(f"{'ok  ' if good else 'FAIL'} {label}: {got!r}")


def run(*options):
    return subprocess.run([sys.executable, str(SCRIPT), "--dir", str(folder), *options],
                          capture_output=True, text=True)


def books(result):
    return [line.split()[0] for line in result.stdout.splitlines() if line[:3].isdigit()]


pairs = run("--one-of", "8,9", "--one-of", "Q10,Q11")
print(pairs.stdout)
check("listed", books(pairs), ["102", "103", "104"])
check("both groups shown", "Q8=1 Q9=2, Q10=3 Q11=4" in pairs.stdout, True)
check("only the offending group shown", "Q8" in pairs.stdout.split("103")[1].split("\n")[0], False)
check("blank counted", "1 more have a blank" in pairs.stdout, True)
check("one group only", books(run("--one-of", "8,9")), ["102", "104"])
check("without --one-of, as before", books(run()), ["104"])
check("unknown question stops", "has no Q12" in run("--one-of", "8,12").stderr, True)
check("shared question stops", run("--one-of", "8,9", "--one-of", "9,10").returncode, 1)
check("one question is not a group", run("--one-of", "8").returncode, 2)
print(f"FAILURES: {failures}")
