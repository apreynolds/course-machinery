# test-letters.py — check final letter grades and the second look, on invented marks
# Usage: uv run --with openpyxl python3 test-letters.py
import contextlib
import importlib.machinery
import importlib.util
import io
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.dont_write_bytecode = True
ADMIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ADMIN))
loader = importlib.machinery.SourceFileLoader("student_record", str(ADMIN / "student-record"))
spec = importlib.util.spec_from_loader("student_record", loader)
sr = importlib.util.module_from_spec(spec)
loader.exec_module(sr)
gb = sr.gradebook

folder = Path(tempfile.mkdtemp())
(folder / "letters.csv").write_text(
    "letter,from,second-look\nA+,93,\nA,85,\nA-,80,\nB+,75,\nB,70,\nB-,65,\nC+,60,\nC,50,\nD,46,yes\nF,0,\n")
(folder / "scheme.csv").write_text(
    "category,weight,rule,second-look-weight\nTests,40,ranked-1-2-3,10\n"
    "Homework,10,single,10\nFinal Exam,50,single,80\n")
letters = gb.read_letter_grades(folder / "letters.csv")
scheme = gb.read_grading_scheme(folder / "scheme.csv")
failures = 0


def check(label, got, want):
    global failures
    good = got == want
    failures += not good
    print(f"{'ok  ' if good else 'FAIL'} {label}: {got!r}" + ("" if good else f" (wanted {want!r})"))


for mark, want in ((0, "F"), (45, "F"), (45.01, "D"), (49, "D"), (49.1, "C"),
                   (50.000000000000007, "C"), (59.0, "C"), (59.2, "C+"), (92, "A"),
                   (92.3, "A+"), (100, "A+")):
    check(f"letter for {mark}", gb.letter_of(mark, letters)["letter"], want)
check("no file, no letters", gb.read_letter_grades(folder / "absent.csv"), [])

# A whole student at a time, through the real calculation.
assessments = [{"title": t, "due": sr.date(2026, 12, 1), "category": t, "track": "", "items": [t]}
               for t in scheme]
items = {t: {"max": 100.0} for t in scheme}


def result(tests, homework, exam):
    grades = {"Tests": tests, "Homework": homework, "Final Exam": exam}
    marked = {t: (9, 10) for t in scheme}
    return gb.standing(grades, "", assessments, scheme, items, marked, sr.date(2026, 12, 20))


saved = result(30, 60, 62)      # 12 + 6 + 31 = 49; second look 3 + 6 + 49.6 = 58.6
stuck = result(55, 60, 40)      # 22 + 6 + 20 = 48; second look 5.5 + 6 + 32 = 43.5
passed = result(80, 80, 80)
failed = result(20, 20, 45)     # 8 + 2 + 22.5 = 32.5: an F, so no second look
absent = result(80, 80, None)   # no exam mark
exempt = result(80, 80, "exempt")
check("saved: mark", round(saved["mark"], 6), 49.0)
check("saved: second look", round(gb.second_look_mark(saved, scheme), 6), 58.6)
check("stuck: second look", round(gb.second_look_mark(stuck, scheme), 6), 43.5)
check("a blank exam is not final", gb.is_final(absent), False)
check("an exempt exam is not final", gb.is_final(exempt), False)
check("everything in is final", gb.is_final(saved), True)


def shown(students):
    standings = [({"name": n, "section": "FR01A", "id": n}, r) for n, r in students]
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        sr.print_letters(SimpleNamespace(scheme=scheme), standings, letters)
    return out.getvalue()


text = shown([("Saved", saved), ("Stuck", stuck), ("Passed", passed),
              ("Failed", failed), ("Absent", absent)])
print(text)
rows = {line.split()[0]: line.split() for line in text.splitlines() if line.strip()}
check("D before and after", (rows["D"][2], rows["D"][4]), ("2", "1"))
check("C before and after", (rows["C"][2], rows["C"][4]), ("0", "1"))
check("saved goes from D to C", "D -> C" in " ".join(rows["Saved"]), True)
check("stuck keeps the D", "D, no change" in " ".join(rows["Stuck"]), True)
check("F gets no second look", "Failed" in text, False)
check("no exam: named, not counted", (rows["all"][1], "Absent, FR01A" in text), ("4", True))
check("before the exam: no letters", "none yet" in shown([("Absent", absent)]), True)
print(f"FAILURES: {failures}")
