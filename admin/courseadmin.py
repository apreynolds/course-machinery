# courseadmin.py — the plumbing under test-admin and student-record: paths, the report, the readers
# Usage: imported by test-admin and student-record; not run directly.
#
# Not a program; there is nothing to run here. test-admin produces every piece
# of paper a test needs -- the per-section attendance sheets, the Print Services
# order, and the envelope split -- and this is the half of it that is not about
# any one of those: where things are, how the run reports on itself, and how
# each data file is read.
#
# WHY IT IS A SEPARATE FILE. It began as what two scripts had in common,
# make-attendance-sheets and make-print-job. They are one script now, and this
# stayed apart because the division still earns its keep: test-admin reads as
# the job, top to bottom, and this reads as the facts the job stands on.
#
# WHY IT CAN BE A PLAIN SIBLING IMPORT. Python puts a script's own directory on
# sys.path[0] before anything else -- so `import courseadmin' resolves here with
# no path manipulation, no package, and no installation.
#
# WHAT BELONGS HERE is what does not depend on the paperwork being made.
# Deliberately not here: latex_escape and check_typesettable (about typesetting
# student names), compile_sheet, and every piece of the booklet arithmetic.
#
# PORTING TO ANOTHER COURSE: nothing here is edited. This file is shared across
# courses (it lives in the machinery submodule), so the two facts that differ
# from one offering to the next -- the course number, and the Team's OneDrive
# folder that the class lists, sac-students.xlsx and the output hang off -- are
# read from the course's own course-info/admin-settings.csv. Everything else
# adapts on its own from course-sections.csv.

import argparse
import csv
import os
import re
import sys
import unicodedata
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

# THE ONE THIRD-PARTY IMPORT, and it is guarded on purpose. Everything else here
# is stdlib; openpyxl arrives through the uv inline block at the top of each
# script, so importing this module in a bare `python3' for a quick poke would
# otherwise die on a traceback that says nothing useful. Guarded, the failure is
# deferred to the one function that needs it -- see read_sac_students.
try:
    from openpyxl import load_workbook
except ImportError:
    load_workbook = None

# WHERE THINGS ARE. The starting point is this file's own location and never the
# cwd, so the scripts work however they are invoked. But its location is not
# itself the answer: the generator has lived in _admin/, in a subdirectory of it,
# in .course-machinery-local/, and now in the shared machinery at
# .course-machinery/admin/. So the COURSE is found by walking up from here, and
# everything else is named relative to that.
SCRIPT_DIR = Path(__file__).resolve().parent

# The course's data folder, by name. It holds the facts about this offering --
# sections, rooms, dates, the print order -- and is visible because colleagues
# edit it. The same folder is on TEXINPUTS, which is how the LaTeX packages
# find the very same files (see .course-machinery/latexmkrc-shared).
DATA_DIR_NAME = "course-info"

# The name to put in front of an error message. Taken from argv rather than
# hardcoded, so that the program which was run owns its errors:
# `test-admin: error: ...', not this file's name.
PROGRAM = Path(sys.argv[0]).name or "courseadmin"


def find_repo_root():
    """The course repository this script was run from -> a directory, or None.

    The course is the first ancestor that holds a course-info/ folder.

    NOT "THE FIRST ANCESTOR HOLDING .git", which is what this used to ask. This
    file now lives in a git SUBMODULE (.course-machinery/), and a submodule has
    a .git of its own -- so that test stopped one level too early and named the
    machinery as the course. Nothing would have failed loudly: the data folder
    would simply not have been found. A course-info/ folder is the thing a
    course has and the machinery does not, so it is the honest landmark.

    The walk still stops at the first hit, so a script run from one course's
    checkout of the machinery can only ever find that course.
    """
    for directory in [SCRIPT_DIR, *SCRIPT_DIR.parents]:
        if (directory / DATA_DIR_NAME).is_dir():
            return directory
    return None


def find_data_dir(repo_root):
    """The course's data folder, <repo>/course-info -> a directory, or None.

    NAMED, NOT SEARCHED FOR. This used to walk up from the script looking for
    course-sections.csv, which worked while the data sat beside the scripts or
    above them. It is now a SIBLING of the scripts' directory, and a walk
    upward never looks sideways, so the folder is named outright -- the same
    way BUILD_DIR is, below, and for the same reason.

    ONLY EVER INSIDE THIS REPOSITORY. Looking further afield could pick up
    ANOTHER course's course-sections.csv, and the sheets would then be built
    for the wrong course's sections without a word of complaint. Better to find
    nothing and say so, which is what returning None arranges.

    course-sections.csv is the test for "this is the right folder" because it
    is the course's definition: it says which sections exist, in what order,
    and who teaches them.
    """
    if repo_root is None:
        return None
    candidate = repo_root / DATA_DIR_NAME
    if (candidate / "course-sections.csv").is_file():
        return candidate
    return None


REPO_ROOT = find_repo_root()
DATA_DIR = find_data_dir(REPO_ROOT)
SECTIONS_CSV = (DATA_DIR or SCRIPT_DIR) / "course-sections.csv"

# Where the attendance sheet is BUILT: TESTS/ADMIN/ in the course tree, the same
# place the Team keeps it (Tests/ADMIN), beside the tests themselves. It
# is a scratch directory now -- the generated .tex is written and compiled here,
# and the PDF is then moved to OUTPUT_DIR (below), so between runs it holds only
# the .latexmkrc a build needs. Built in the repo rather than in OUTPUT_DIR
# because .latexmkrc finds the machinery by walking up to .course-machinery/,
# which it can only do from inside the course tree.
#
# NAMED OUTRIGHT, not derived from the data directory. It used to be
# `DATA_DIR / "test-docs"', which was true only while the data sat in _admin/
# beside its own output subdirectory. When the data moved that expression
# quietly followed it and pointed at a directory that did not exist -- the
# generator would have created a test-docs/ beside the data and written student
# names into it. The output directory and the data directory are separate facts
# now, so this states it rather than inferring it.
#
# The attendance sheet's layout is attendance.sty, which no longer has to live in
# this directory: it sits in .course-machinery/admin/ and is found by name on
# TEXINPUTS, like everything else the documents load.
BUILD_DIR = (REPO_ROOT / "TESTS" / "ADMIN") if REPO_ROOT else SCRIPT_DIR


def find_mirror_dir():
    """Where build-pdfs sends built PDFs -> a directory, or None.

    The repo's top-level .MIRRORDIR names it. That file is git-ignored and
    differs per machine, which is the point of reading it: the mirror is in
    iCloud on one computer and could be anywhere on a colleague's, and a path
    written into this script would be right for exactly one person.

    THE FILE HAS OTHER LINES IN IT, and this reads it the way build-pdfs'
    parse_dest_file does so the two agree on which one is the mirror:

      blank lines, # comments      ignored
      BOTH / COPY                  a keyword about keeping a local copy
      `Label: /some/path'          a named destination for `%! copies:'
      anything else                THE MIRROR -- the first such line wins

    The mirror repeats the repo's own tree, so the tests are in its TESTS/.
    None when there is no .MIRRORDIR, it names no mirror, or the directory it
    names is not there (iCloud or OneDrive not signed in, most likely).
    """
    if REPO_ROOT is None:
        return None
    mirrordir_file = REPO_ROOT / ".MIRRORDIR"
    if not mirrordir_file.is_file():
        return None

    for line in mirrordir_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.casefold() in ("both", "copy"):
            continue
        # A label line is a word, a colon, then a space: `Tests: /path'. The
        # space is what tells it from a path that merely contains a colon.
        label, colon, rest = line.partition(":")
        is_label = (
            colon
            and rest[:1].isspace()
            and label.replace("-", "").replace("_", "").isalnum()
        )
        if is_label:
            continue
        mirror = Path(line).expanduser()
        return mirror if mirror.is_dir() else None
    return None


# ---------------------------------------------------------------------------
# PORTING: the team's shared OneDrive folder, named for the course and the term.
#
# Built from Path.home() rather than a literal path so the username is not baked
# into a tracked file; the rest is the team's OneDrive layout and is the same on
# both machines. Three things in it are what the scripts actually touch:
#
#   General/exported-classlists/   the registrar's exports
#   General/student-records-that-we-maintain/sac-students.xlsx
#                                  who writes at the SAC
#   Tests/ADMIN/                   everything test-admin produces
#
# Those are math1003's folder names, and the defaults; a course whose Team is
# laid out differently names its own in admin-settings.csv (see below).
#
# NEITHER FALLS BACK TO A LOCAL COPY, and for the same reason: a stale local file
# quietly standing in for the shared one is the exact failure a shared folder
# exists to avoid. A missing class list stops the sheet for that instructor's
# sections; a missing sac-students.xlsx falls back to the ballpark, which
# over-prints -- see read_sac_students.
#
# WHY A WORKBOOK AND NOT A CSV, since everything else here is CSV: this is the
# one shared file the OTHER THREE INSTRUCTORS edit themselves. A .csv in a Teams
# document library opens read-only in Excel and offers only to convert itself,
# so it cannot be edited in place; an .xlsx opens for editing in the browser and
# co-authors, so four people can add rows without producing the sync-conflict
# duplicates a shared .csv would. The cost is this file's one dependency.
# ---------------------------------------------------------------------------

# THE FACTS THAT DIFFER FROM ONE OFFERING TO THE NEXT live in the course, not
# here: course-info/admin-settings.csv, two columns, `setting' and `value'.
#
#   course_number   1003 -- used in the paperwork's headings and to recognise
#                   the registrar's exports, whose file names carry it
#   team_dir        the Team's OneDrive folder, written relative to your home
#                   directory; it is named for the course and the term
#
# OPTIONAL, one per folder the scripts read, each written relative to team_dir.
# Leave a row out to get math1003's folder, shown after the name:
#
#   roster_folder      General/exported-classlists
#                      the class lists exported from the registrar's system
#   records_folder     General/student-records-that-we-maintain
#                      sac-students.xlsx and TAs-and-other-staff.csv, read;
#                      grades-thus-far.xlsx, written
#   d2l_grades_folder  General/grades-exported-from-d2l
#   crowdmark_folder   General/crowdmark-exports
#
# One setting per folder, not one parent folder, because Teams differ in how
# they nest them: math1013 keeps all four inside a records folder.
#
# They were constants in these scripts while the scripts belonged to one
# course. Now that the scripts are shared, a constant here would be wrong for
# every course but one.
SETTINGS_CSV = (DATA_DIR or SCRIPT_DIR) / "admin-settings.csv"
REQUIRED_SETTINGS = ("course_number", "team_dir")


def read_admin_settings():
    """admin-settings.csv -> {setting: value}. Stops the program if it cannot.

    Runs once, when this module is imported, because the paths below are built
    from what it returns. That is too early to use die() (defined further
    down), so a failure here prints its own message and exits the same way.
    """
    def stop(message):
        print(f"{PROGRAM}: error: {message}", file=sys.stderr)
        sys.exit(1)

    if DATA_DIR is None:
        stop(
            f"no {DATA_DIR_NAME}/ folder holding course-sections.csv was found "
            f"above {SCRIPT_DIR}, so there is no course to work on. Run this "
            f"from a course's own checkout of the machinery."
        )
    if not SETTINGS_CSV.is_file():
        stop(
            f"{SETTINGS_CSV} not found. It needs a header line `setting,value' "
            f"and one row for each of: {', '.join(REQUIRED_SETTINGS)}."
        )

    settings = {}
    with SETTINGS_CSV.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            name = (row.get("setting") or "").strip()
            if name:
                settings[name] = (row.get("value") or "").strip()

    missing = [name for name in REQUIRED_SETTINGS if not settings.get(name)]
    if missing:
        stop(
            f"{SETTINGS_CSV.name} has no value for: {', '.join(missing)}. "
            f"It needs a header line `setting,value' and a row for each."
        )
    return settings


SETTINGS = read_admin_settings()
COURSE_NUMBER = SETTINGS["course_number"]
TEAM_DIR = Path.home() / SETTINGS["team_dir"]


def team_folder(setting, default):
    """A folder inside the Team: the setting's value if given, else default.

    `or' rather than a .get() default, so a row that is present but empty
    also falls back, instead of meaning team_dir itself by accident.
    """
    return TEAM_DIR / (SETTINGS.get(setting) or default)


DEFAULT_ROSTER_DIR = team_folder("roster_folder", "General/exported-classlists")
RECORDS_DIR = team_folder("records_folder", "General/student-records-that-we-maintain")
SAC_STUDENTS_XLSX = RECORDS_DIR / "sac-students.xlsx"
STAFF_CSV = RECORDS_DIR / "TAs-and-other-staff.csv"
GRADES_SPREADSHEET = RECORDS_DIR / "grades-thus-far.xlsx"
GRADES_DIR = team_folder("d2l_grades_folder", "General/grades-exported-from-d2l")
CROWDMARK_DIR = team_folder("crowdmark_folder", "General/crowdmark-exports")

# Where the finished paperwork goes: the Team's Tests/ADMIN, beside the tests
# themselves. The attendance-sheet PDF and the test's workbook land here
# and nowhere else -- not in the repo, not in the iCloud mirror. The Team is
# shared only with the other instructors, who see all of this anyway.
OUTPUT_DIR = TEAM_DIR / "Tests" / "ADMIN"

# The file the workbook replaced. Not read -- only noticed, so that a leftover
# copy cannot quietly look like the live list. See read_sac_students.
SAC_STUDENTS_RETIRED_CSV = RECORDS_DIR.parent / "sac-students.csv"
# ---------------------------------------------------------------------------

PRINT_JOB_CSV = (DATA_DIR or SCRIPT_DIR) / "print-job.csv"
ASSESSMENTS_CSV = (DATA_DIR or SCRIPT_DIR) / "assessments.csv"
GRADING_SCHEME_CSV = (DATA_DIR or SCRIPT_DIR) / "grading-scheme.csv"
LETTER_GRADES_CSV = (DATA_DIR or SCRIPT_DIR) / "letter-grades.csv"
INSTRUCTORS_CSV = (DATA_DIR or SCRIPT_DIR) / "instructors.csv"

# Settings that must be present in print-job.csv, and must be whole numbers.
# Policy rather than form answers, which is why they carry no label there.
# Each is the DEFAULT offered at one of test-admin's questions, not a fixed
# figure: spare_per_section and sac_cushion can be overridden at the prompt, and
# sac_fallback stands in when sac-students.xlsx cannot be read.
REQUIRED_NUMBERS = ("spare_per_section", "sac_fallback", "sac_cushion")


#%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%
#% THE REPORT
#%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%
# NOTHING IS PRINTED WHEN IT HAPPENS. Every line the script has to say is held
# here and emitted in a block, at a moment someone is reading: just before each
# question (the lines so far are what the question is about), and once more at
# the very end. A warning raised while a table is half-built therefore still
# lands under that table, not in the middle of it.
#
# Two lists, not one, because a leading table has to come first however late a
# warning was raised: warnings are often discovered while building the very data
# the table reports on.
report_table = []
report_warnings = []
warning_count = 0

# Colour only for a terminal. Redirected to a file or through a pager, escape
# codes are noise, so both a tty and the absence of NO_COLOR are required.
# NO_COLOR is the informal cross-tool convention: any value at all means off.
USE_COLOUR = sys.stderr.isatty() and "NO_COLOR" not in os.environ

COLOURS = {"red": "\033[31m", "yellow": "\033[33m", "green": "\033[32m",
           "cyan": "\033[36m", "heading": "\033[1;36m",
           "bold": "\033[1m", "dim": "\033[2m"}


def paint(text, colour):
    """Wrap text in an ANSI colour, or return it untouched when not a terminal."""
    if not USE_COLOUR:
        return text
    return f"{COLOURS[colour]}{text}\033[0m"


def say(line):
    """Add a line to the report's leading table."""
    report_table.append(line)


def warn(message):
    """Note a problem without stopping. Nothing here belongs on the sheet."""
    global warning_count
    warning_count += 1
    report_warnings.append(f"  {paint('!', 'yellow')} {message}")


def count_warning():
    """Count a problem whose text is already in the table.

    warn() does two things -- records a message and bumps the tally. This is the
    other half, for a row that belongs in the leading table rather than in the
    warning list. A stale-class-list row is the case that needs it: routing a bad
    row through warn() would put an "!" marker on some rows of a table and not
    others, but it still has to reach the final count or the tally would
    understate the trouble.

    A function rather than `global warning_count' at the call site, because the
    call site is now in another module and the global statement there would
    quietly bind a second, unrelated counter.
    """
    global warning_count
    warning_count += 1


def flush_report(tally=True):
    """Print everything collected since the last flush.

    `tally' adds the running count of warnings as a last line. That line is for
    the END of a run -- it is the verdict -- so the flushes before a question
    pass tally=False and show only the lines themselves. The count is never
    reset: it is the whole run's, whichever flush reports it.

    Also called from die(), so a fatal error still shows the table and any
    warnings gathered before it -- those are usually the context that explains
    the error.
    """
    # stdout is block-buffered when redirected, so lines printed there would
    # otherwise surface after this block rather than before it.
    sys.stdout.flush()
    if report_table or report_warnings:
        print("", file=sys.stderr)
        for line in report_table + report_warnings:
            print(line, file=sys.stderr)
    if tally and warning_count:
        print(
            paint(f"  {warning_count} warning(s) -- check before printing.", "yellow"),
            file=sys.stderr,
        )
    sys.stderr.flush()
    report_table.clear()
    report_warnings.clear()


def die(message):
    flush_report()
    print(paint(f"{PROGRAM}: error: {message}", "red"), file=sys.stderr)
    sys.exit(1)


def ensure_output_dir():
    """OUTPUT_DIR, created if need be -- but only its last level.

    Tests/ must already be there. If it is not, OneDrive is not signed in or not
    synced, and creating the whole chain would build a plausible-looking Team
    folder on the local disk that never reaches anyone. Better to stop and say so.
    """
    if not OUTPUT_DIR.parent.is_dir():
        die(
            f"{OUTPUT_DIR.parent} not found, so there is nowhere to put the "
            f"output. Is OneDrive signed in and synced?"
        )
    OUTPUT_DIR.mkdir(exist_ok=True)
    return OUTPUT_DIR


#%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%
#% THE COURSE'S SHAPE
#%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%

def parse_test_number(value):
    """Check N before it reaches a heading and a filename.

    N is interpolated into test-{N}-attendance-sheet.tex and test-{N}.xlsx,
    so an unchecked value fails late and obscurely: a path lands a directory
    separator in the middle of the filename and the script dies in write_text on
    a directory that was never going to exist. Checking here turns that into one
    line from argparse.

    The mistake worth naming is passing a data file instead -- a reasonable guess
    at "run it on my roster", but every data file these scripts read is found for
    them, and N really is only the number printed on the paperwork.
    """
    if value.isdigit() and int(value) > 0:
        return value

    looks_like_a_file = (
        "/" in value or value.lower().endswith((".csv", ".tsv", ".pdf"))
        or "section-rosters" in value
    )
    if looks_like_a_file:
        raise argparse.ArgumentTypeError(
            f"{value!r} looks like a data file, not a test number. The data "
            f"files are found automatically; N is just the number printed on "
            f"the paperwork, e.g. `{PROGRAM} 2'."
        )
    raise argparse.ArgumentTypeError(
        f"{value!r} is not a positive whole number, e.g. 2"
    )


def read_sections():
    """course-sections.csv -> {section: {...}}, in the order it lists them.

    That order is the page order of the attendance sheets and the booklet order
    of the print job, which is why this keeps an OrderedDict rather than sorting:
    the CSV is already FR01A..FR24A and it is the file a human would edit if that
    ever needed to change.

    THE DAY IS CARRIED RAW, not normalised or validated here. This function's job
    is to report what the CSV says. test-admin's split_by_day, which divides the
    whole order on it, is the right place to be strict, because that is where a
    misspelt day would silently under-order.
    """
    if DATA_DIR is None:
        die(
            f"course-sections.csv not found in {DATA_DIR_NAME}/ at the top "
            f"of the repository ({REPO_ROOT}). It is what says which sections "
            "exist, so there is nothing to build without it."
        )
    if not SECTIONS_CSV.exists():
        die(f"{SECTIONS_CSV} not found")

    sections = OrderedDict()
    with SECTIONS_CSV.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            code = (row.get("Section") or "").strip()
            if not code:
                continue
            # The Enrolment column is "22/25" -- registered over capacity. Only
            # the registered half is of interest: it is what the order is
            # computed from, and what the class lists are checked against.
            enrolment = (row.get("Enrolment") or "").strip()
            registered = None
            if "/" in enrolment:
                head = enrolment.split("/", 1)[0].strip()
                if head.isdigit():
                    registered = int(head)
            elif enrolment.isdigit():
                registered = int(enrolment)
            sections[code] = {
                "ta": (row.get("TA") or "").strip(),
                "instructor": (row.get("Instructor") or "").strip(),
                "day": (row.get("Day") or "").strip(),
                "room": (row.get("Room") or "").strip(),
                "registered": registered,
            }

    if not sections:
        die(f"{SECTIONS_CSV} has no section rows")
    return sections


#%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%
#% THE PRINT JOB'S FIXED ANSWERS
#%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%

def read_print_job():
    """print-job.csv -> (form fields in file order, settings by name).

    THE FILE IS THE FORM. Its rows are in the order the web form asks its
    questions, and each carries the question's own wording in `label', so when
    Print Services rearranges or renames a field the fix is one line of CSV and
    no code. That is also why the order here is the order of the output: reading
    down the generated file and down the web page should be the same motion.

    A row with an EMPTY LABEL is not a question -- it is a setting (a policy
    number, a URL) that the script or the reader wants but the form never asks
    for. That is the whole distinction; nothing else separates the two kinds.
    """
    if not PRINT_JOB_CSV.exists():
        die(
            f"{PRINT_JOB_CSV} not found. It holds the form's fixed answers -- "
            f"your name, the account number, the pickup choice -- and the "
            f"policy numbers ({', '.join(REQUIRED_NUMBERS)})."
        )

    fields, settings = [], {}
    with PRINT_JOB_CSV.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = {"field", "label", "value"} - set(reader.fieldnames or [])
        if missing:
            die(
                f"{PRINT_JOB_CSV.name} is missing column(s) "
                f"{', '.join(sorted(missing))}; it needs field, label, value."
            )
        for row in reader:
            name = (row.get("field") or "").strip()
            if not name:
                continue
            label = (row.get("label") or "").strip()
            value = (row.get("value") or "").strip()
            settings[name] = value
            if label:
                fields.append((name, label, value))

    for name in REQUIRED_NUMBERS:
        if name not in settings:
            die(f"{PRINT_JOB_CSV.name} has no `{name}' row")
        if not settings[name].isdigit():
            die(
                f"{PRINT_JOB_CSV.name}: `{name}' is {settings[name]!r}, which is "
                f"not a whole number"
            )
    return fields, settings


#%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%
#% THE CLASS LISTS
#%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%
# Here rather than in test-admin because student-record reads them too, and two
# copies of these rules would drift apart. test-admin's header explains why the
# registrar's export needs this much reading.

# What the class lists are called, e.g.
#   section-rosters_MATH_1003_FR01A_2026-08-23_9_06 PM.csv
#   section-rosters_MATH-1003-FR22A_2026-10-29_11_46 AM.csv
#
# BROADER THAN WHAT FILENAME_SECTION_RE ACCEPTS, ON PURPOSE. A file this misses is
# ignored without a word, while one that reaches the pattern below and fails gets
# a warning that names it. So a new variation on the name is reported, and does
# not just look like an instructor who never sent a class list.
ROSTER_GLOB = "section-rosters_*.csv"

# The nominal section AND the export time, both taken from that filename.
#
# See WHY THE CLASS LISTS NEED A SCRIPT in test-admin's header for why the section here is load-bearing. The
# timestamp is what lets the shared folder simply accumulate: the newest export
# per instructor wins and nobody has to delete anything.
#
# THE SECTION CODE IS CAPTURED GENERICALLY, not matched against a pattern. It
# used to be FR\d{2}A, which is right for this course and wrong for the next one
# along -- MATH 1013's sections are FR01B, so that pattern would match nothing
# and the run would end at "no class lists in ...", a message pointing nowhere
# near the cause. What vouches for a code now is membership in
# course-sections.csv, tested in select_current_exports; that check is the only
# validation left, so do not weaken it.
#
# Nothing anchors the end, so a second download in one browser session --
# "... 9_06 PM (1).csv" -- still parses.
#
# THE COURSE AND SECTION MAY BE JOINED BY HYPHENS OR UNDERSCORES, because the 26f
# exports came in both forms.
FILENAME_SECTION_RE = re.compile(
    rf"section-rosters_MATH[-_]{COURSE_NUMBER}[-_]([A-Z0-9]+)_"
    rf"(\d{{4}}-\d{{2}}-\d{{2}}_\d{{1,2}}_\d{{2}} [AP]M)"
)

# The registrar's timestamp format: 2026-08-23_9_06 PM. %I is the 12-hour clock
# and tolerates the unpadded hour.
EXPORT_TIME_FORMAT = "%Y-%m-%d_%I_%M %p"

# The suffix that overrides it. The asterisks are literal in the export, hence
# the escaping; the trailing $ anchors it so a student whose name somehow
# contained the phrase mid-string would not be silently truncated.
#
# THE SEPARATORS VARY, as they do in the filename: 26f exports came with both
# MATH*1003*FR14A and MATH*1003-FR14A, consistently within any one file.
CROSSLIST_RE = re.compile(
    rf"\s+cross-listed as MATH[*_-]{COURSE_NUMBER}[*_-]([A-Z0-9]+)\s*$"
)

# A cross-listing in some other wording. Looked for only in a name the pattern
# above did not match, where it means the student is about to be put in the
# filename's section by mistake, so read_class_list warns.
CROSSLIST_LOOSE_RE = re.compile(r"cross-?\s*listed|\bMATH\W*\d", re.IGNORECASE)

# The mark of a student who has left the section. NOT ANCHORED, unlike the suffix
# above, so it is found on either side of a cross-listing; it is removed first, so
# that the cross-listing is then at the end of the name, where its pattern wants it.
DROPPED_RE = re.compile(r"\s*\(\s*dropped\s+(\d{4}-\d{2}-\d{2})\s*\)", re.IGNORECASE)

# A drop in some other wording: the date in another format, say. Left in the class
# and warned about, since the export no longer says plainly what it means.
DROPPED_LOOSE_RE = re.compile(r"\(\s*dropped\b", re.IGNORECASE)

def export_time(path, stamp_text):
    """When this class list was exported.

    The filename's timestamp is preferred because it records when the registrar
    produced the data, which is the thing that goes stale. The file's mtime only
    records when the file happened to land in the folder -- a re-sync or a copy
    between machines can move it, and OneDrive is exactly that kind of folder.
    mtime is the fallback for when the registrar changes the filename format.
    """
    try:
        return datetime.strptime(stamp_text, EXPORT_TIME_FORMAT)
    except ValueError:
        warn(
            f"{path.name}: cannot read the export time {stamp_text!r}; falling "
            f"back to the file's modification time, which may be later than the "
            f"actual export"
        )
        return datetime.fromtimestamp(path.stat().st_mtime)


def select_current_exports(roster_dir, sections):
    """Pick the newest class list per INSTRUCTOR from a folder that accumulates.

    Instructors drop a fresh export in every week or two and never delete
    anything, so the folder holds many generations at once. Returns
    {instructor: (path, nominal_section, exported)}, how many files were looked
    at, and the losers as a list of (path, instructor) for stash_superseded.

    GROUPED BY INSTRUCTOR, NOT BY SECTION CODE, and that is the whole subtlety.
    An instructor's export covers all of their sections whichever one it is
    nominally named for, so the same instructor may file FR07A in September and
    FR09A in October. Keyed by section code those look like two independent
    sources and both would be read, silently double-counting every section that
    instructor teaches. Keyed by instructor, October simply supersedes September.
    """
    if not roster_dir.is_dir():
        die(
            f"class-list folder not found:\n  {roster_dir}\n"
            f"If this is the shared OneDrive folder, it may not be mounted or "
            f"synced yet. Pass --roster-dir to build from somewhere else -- but "
            f"note that an old local copy will produce confidently wrong sheets."
        )

    roster_files = sorted(roster_dir.glob(ROSTER_GLOB))
    # The anonymised sample is not a class list.
    roster_files = [p for p in roster_files if not p.stem.endswith("-DEMO")]
    if not roster_files:
        die(f"no {ROSTER_GLOB} files in {roster_dir}")

    current = {}
    recognised = []
    for path in roster_files:
        match = FILENAME_SECTION_RE.search(path.name)
        if not match:
            # A WARNING, NOT AN ERROR: this is a shared folder that will collect
            # stray files over a term, and one of them must not stop the build.
            # Safe to be lenient because a class list skipped here is not lost
            # quietly -- that instructor's sections turn up in the freshness
            # report as absent and in the PDF as "No class-list data" pages.
            warn(
                f"{path.name}: not a recognisable class-list filename, skipped. "
                f"If this is a class list that was renamed, restore the "
                f"registrar's original name -- the filename is the only record "
                f"of which section the un-suffixed students belong to."
            )
            continue

        nominal_section, stamp_text = match.group(1), match.group(2)
        if nominal_section not in sections:
            warn(
                f"{path.name}: section {nominal_section} is not in "
                f"course-sections.csv, skipped"
            )
            continue

        instructor = sections[nominal_section]["instructor"] or nominal_section
        exported = export_time(path, stamp_text)
        recognised.append((path, instructor))
        if instructor not in current or exported > current[instructor][2]:
            current[instructor] = (path, nominal_section, exported)

    if not current:
        die(f"no usable class lists in {roster_dir}")

    superseded = [
        (path, instructor) for path, instructor in recognised
        if path != current[instructor][0]
    ]
    return current, len(roster_files), superseded


def read_class_list(path, nominal_section):
    """One class list -> one dict per student: name, id, email, section, dropped.

    `dropped' is the drop date as text, or None for a student still in the course.
    `name' is as the registrar prints it, "Last, First", with the suffixes removed.
    The rules for those suffixes are in test-admin's header.

    THE EMAIL COLUMN IS FOUND BY LOOKING FOR "mail" IN ITS NAME, not by an exact
    name, because nothing else here reads it and it should not be able to stop
    anything else that reads this file. A list without one gives empty emails.

    A CROSS-LISTING THAT CAN'T BE READ IS WARNED ABOUT, once per file with a count.
    Those students still go in the filename's section, there being no better guess.
    """
    unread = 0
    # utf-8-sig: the export carries a byte-order mark, which would otherwise
    # ride along on the first column name and break the DictReader lookup.
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        email_column = next(
            (name for name in reader.fieldnames or [] if "mail" in name.casefold()),
            None,
        )
        for row in reader:
            name = (row.get("Student Name") or "").strip()
            if not name:
                continue  # the export ends with a blank line

            drop_mark = DROPPED_RE.search(name)
            if drop_mark:
                name = DROPPED_RE.sub("", name)

            suffix = CROSSLIST_RE.search(name)
            if suffix:
                section = suffix.group(1)
                name = name[: suffix.start()].strip()
            else:
                section = nominal_section
                if CROSSLIST_LOOSE_RE.search(name):
                    unread += 1

            yield {
                "name": name,
                "id": (row.get("Student ID") or "").strip(),
                "email": (row.get(email_column) or "").strip() if email_column else "",
                "section": section,
                "dropped": drop_mark.group(1) if drop_mark else None,
            }

    if unread:
        warn(
            f"{path.name}: {unread} students have a cross-listing in a form this "
            f"script doesn't know, so they were all put in {nominal_section}. "
            f"Their sections are probably wrong: CROSSLIST_RE in courseadmin.py "
            f"needs to learn the new form."
        )


def same_person(display_name, fold_last, fold_first):
    """Does a class-list name fit a folded last and first name? See match_elsewhere."""
    their_last, _, their_first = display_name.partition(",")
    if fold_name(their_last) != fold_last:
        return False
    theirs = fold_name(their_first)
    return (
        theirs == fold_first
        or theirs.startswith(fold_first + " ")
        or fold_first.startswith(theirs + " ")
    )


#%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%
#% WHO WRITES AT THE SAC
#%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%%
# REGISTERING WITH THE SAC IS NOT WRITING THERE. Some students who register keep
# writing tests in their own tutorial room and use the SAC only for the final
# exam. That is the whole reason sac-students.xlsx has a `writes-at-sac' column
# (math1013's workbook heads it CONFIRMED; either name is read, see below)
# rather than being a bare list of names: presence in the file says nothing about
# where a booklet has to be.
#
# The column is filled in from experience -- nobody knows before a student's
# first test -- and once a student writes at the SAC they carry on doing so, so
# the file converges rather than needing a fresh census every test.
#
# THREE STATES, and the middle one is the point:
#
#   yes      counted at the SAC and NOT in their section. The saving.
#   no       no effect whatever; they sit in their section like anyone else.
#   unknown  counted in BOTH -- the section keeps its booklet AND the SAC gets
#            one. Deliberately over-printing by one sheet per unknown, because
#            the alternative is a student arriving at the SAC to no paper. It is
#            also exactly what the flat ballpark used to buy, now spent only on
#            the people it is genuinely uncertain for.

SAC_YES = {"yes", "y", "true", "1"}
SAC_NO = {"no", "n", "false", "0"}

# Spelled-out unknowns. An EMPTY cell already means unknown and always has; this
# set is for the ones people type on purpose, and `unknown' in particular is an
# option in the workbook's dropdown (see make-sac-workbook). Without this they
# would fall to the else-branch below and be warned about as unrecognised, which
# would put a warning on every row that is honestly answered "not yet".
SAC_UNKNOWN = {"unknown", "?", "tbd", "not yet"}

SAC_COLUMNS = ("last", "first", "section")
# The yes/no/unknown column, under any of these headers (folded, as all the
# headers are). math1003 calls it writes-at-sac; math1013 calls it CONFIRMED,
# with a note to instructors that "yes" means the student HAS written a test
# at the SAC -- the same meaning, so the same rules apply.
SAC_WHERE_HEADERS = ("writes-at-sac", "confirmed")

# The student-ID column is optional, because test-admin has no use for it and a
# row can be added before anyone knows the number. student-record joins on it.
SAC_ID_HEADERS = {"id", "student id", "student-id", "student_id", "studentid"}


def fold_name(text):
    """Casefold and strip accents, for comparing two spellings of one name.

    Used to de-duplicate rows here and, in test-admin, to match a row
    against the registrar's class list. Comparison only -- nothing folded by this
    is ever printed, so it is free to be lossy.
    """
    decomposed = unicodedata.normalize("NFKD", text)
    bare = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(bare.casefold().split())


def read_sac_students(sections):
    """sac-students.xlsx -> (counts, marked, available, rows).

        counts[section]  {"yes": n, "unknown": n}    what the arithmetic needs
        marked[section]  [(last, first), ...]        the `yes' rows, to mark on
                                                     the attendance sheet
        available        False when the file could not be read at all
        rows             every counted row as a dict: number, last, first,
                         section, where, id -- for test-admin to check against
                         the class lists, and for student-record to join on.
                         This file stays hand-maintained: nothing here or there
                         ever writes to it.

    NOT FATAL WHEN ABSENT -- OneDrive may simply not be there. The caller falls
    back to print-job.csv's sac_fallback, which is the old flat ballpark: it
    over-prints, so a missing file wastes paper rather than stranding anyone.
    That is why this warns instead of dying.

    NOTHING IS DROPPED SILENTLY. A row whose section is not in
    course-sections.csv cannot be attributed to a lecture day and so cannot be
    ordered for; it is reported by name-less description and left out, because
    the fix is one character in a shared file and the alternative is a number
    nobody can account for.

    A WORKBOOK RATHER THAN A CSV because three other people edit it in Teams;
    see the PORTING block above. Only the READING changed in that move -- every
    rule below it is the one the CSV had, and the row numbers quoted in warnings
    are now real spreadsheet row numbers, so `Ctrl-G 14' lands on the bad row.
    """
    # A leftover CSV is NOT read, only reported. Two files that could each look
    # like the live list is the same trap as a stale local copy standing in for
    # the shared one, and it is worth a line of noise to close it.
    if SAC_STUDENTS_RETIRED_CSV.exists():
        warn(
            f"{SAC_STUDENTS_RETIRED_CSV.name} is still in the shared folder. "
            f"It is NOT read -- {SAC_STUDENTS_XLSX.name} replaced it. Delete "
            f"the .csv so nobody edits the wrong file."
        )

    if not SAC_STUDENTS_XLSX.exists():
        warn(
            f"{SAC_STUDENTS_XLSX.name} not found in the shared folder, so the "
            f"SAC order falls back to the flat ballpark and no section is "
            f"reduced. (Is OneDrive signed in?)"
        )
        return {}, {}, False, []

    # Only reachable when the script was started some way that skipped uv, since
    # the inline dependency block at the top of each one asks for openpyxl. Fatal
    # rather than a fallback: the file is RIGHT THERE and readable, so quietly
    # over-printing instead of reading it would be a lie about why.
    if load_workbook is None:
        die(
            f"openpyxl is not installed, so {SAC_STUDENTS_XLSX.name} cannot be "
            f"read. Run this script directly (./{PROGRAM}) and uv will fetch "
            f"it, or use `uv run --script {PROGRAM}'."
        )

    # data_only so a cell holding a formula gives its cached value rather than
    # the formula text; read_only because nothing here writes and the sheet may
    # be open in Excel at the other end of OneDrive. A file caught mid-sync
    # raises rather than returning nonsense, and that is the case this catches:
    # treat it exactly like a missing file, which over-prints.
    try:
        workbook = load_workbook(
            SAC_STUDENTS_XLSX, read_only=True, data_only=True
        )
    except Exception as problem:
        warn(
            f"{SAC_STUDENTS_XLSX.name} could not be opened ({problem}). It may "
            f"be part-way through syncing, or open for editing. Falling back "
            f"to the ballpark, which over-prints."
        )
        return {}, {}, False, []

    counts, marked, seen, kept = {}, {}, {}, []
    try:
        rows = workbook.active.iter_rows(min_row=1, values_only=True)

        # BY HEADER NAME, NEVER BY POSITION -- the same rule DictReader gave the
        # CSV, and it matters more now: four people share this sheet and someone
        # will eventually insert a column. Folded so a stray capital or a
        # trailing space typed into a header does not fail the whole file.
        header = next(rows, None) or ()
        column = {
            str(name).strip().casefold(): index
            for index, name in enumerate(header)
            if name is not None
        }
        where_header = next((name for name in SAC_WHERE_HEADERS if name in column), None)
        missing = sorted(set(SAC_COLUMNS) - set(column))
        if where_header is None:
            missing.append(" or ".join(SAC_WHERE_HEADERS))
        if missing:
            warn(
                f"{SAC_STUDENTS_XLSX.name} is missing column(s) "
                f"{', '.join(missing)}; it needs {', '.join(SAC_COLUMNS)}, and "
                f"{' or '.join(SAC_WHERE_HEADERS)}. Falling back to the ballpark."
            )
            return {}, {}, False, []

        def field(row, name):
            """One cell as clean text: blank for empty, str() for a number."""
            index = column[name]
            value = row[index] if index < len(row) else None
            return "" if value is None else str(value).strip()

        id_header = next((name for name in column if name in SAC_ID_HEADERS), None)

        # start=2 because the header was row 1, so `row' counts as Excel counts.
        for number, row in enumerate(rows, start=2):
            last = field(row, "last")
            first = field(row, "first")
            section = field(row, "section")
            # Also throws away the run of empty rows Excel leaves below the data:
            # a saved sheet routinely reports more rows than anyone typed into.
            if not (last or first or section):
                continue

            if section not in sections:
                warn(
                    f"{SAC_STUDENTS_XLSX.name} row {number}: section "
                    f"{section!r} is not in course-sections.csv, so this "
                    f"student is not counted in any day's order. Fix the "
                    f"section code."
                )
                continue

            key = (fold_name(last), fold_name(first), section)
            if key in seen:
                warn(
                    f"{SAC_STUDENTS_XLSX.name} row {number} repeats row "
                    f"{seen[key]}, the same student in {section}; counted once. "
                    f"Delete one of them."
                )
                continue
            seen[key] = number

            state = field(row, where_header).casefold()
            if state in SAC_YES:
                where = "yes"
            elif state in SAC_NO:
                where = "no"
            elif state == "" or state in SAC_UNKNOWN:
                where = "unknown"
            else:
                warn(
                    f"{SAC_STUDENTS_XLSX.name} row {number}: {where_header} is "
                    f"{state!r}, which is neither yes nor no. Treating it as "
                    f"not yet known, which orders a booklet in both places."
                )
                where = "unknown"

            kept.append({
                "number": number,
                "last": last,
                "first": first,
                "section": section,
                "where": where,
                # Excel may hold an ID as the number 3712345.0.
                "id": field(row, id_header).removesuffix(".0") if id_header else "",
            })
            tally = counts.setdefault(section, {"yes": 0, "unknown": 0})
            if where == "yes":
                tally["yes"] += 1
                marked.setdefault(section, []).append((last, first))
            elif where == "unknown":
                tally["unknown"] += 1
    finally:
        # A read_only workbook holds the file open until told otherwise.
        workbook.close()

    return counts, marked, True, kept
