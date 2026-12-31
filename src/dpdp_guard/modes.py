"""Quick, Standard and Deep scan modes (spec §5 RUN-02). Standard is the default.

Each mode is a set of maxima. Lower installation safety limits always win, and nothing here ever raises a limit
silently, switches mode, authenticates or retries later. The plan is shown before any access.
"""

from __future__ import annotations

MODES = {
    "quick": {
        "label": "Quick",
        "web_pages": 10,
        "web_depth": 2,
        "web_seconds": 40,  # v3: a Quick scan finishes within 45 seconds (the time limit plus start-up)
        "journeys": ("before_choice", "reject"),
        "repo_files": 500,
        "repo_seconds": 40,
        "db_values": 0,
        "db_cells": 0,
        "db_seconds": 60,
        "summary": "Screening only: key pages, metadata and priority code. No release decision.",
    },
    "standard": {
        "label": "Standard",
        "web_pages": 50,
        "web_depth": 4,
        "web_seconds": 300,  # it stops when its pages are read, usually in 1 to 2 minutes; this is for slow sites
        "journeys": ("before_choice", "reject", "accept", "preferences"),
        "repo_files": 10_000,
        "repo_seconds": 110,
        "db_values": 100,
        "db_cells": 25_000,
        "db_seconds": 300,
        "summary": "The default. Enough coverage for a rating and a release decision.",
    },
    "deep": {
        "label": "Deep",
        "web_pages": 250,
        "web_depth": 6,
        "web_seconds": 900,
        "journeys": ("before_choice", "reject", "accept", "preferences"),
        "repo_files": 100_000,
        "repo_seconds": 1200,
        "db_values": 1000,
        "db_cells": 250_000,
        "db_seconds": 1800,
        "summary": "Expanded scope. Takes longer and reads more. Needs explicit confirmation.",
    },
}
DEFAULT = "standard"


def normalise(mode: str | None) -> str:
    """Scan mode name, defaulting to 'standard' for anything unknown."""
    m = (mode or "").strip().lower()
    return m if m in MODES else DEFAULT


def allowed(mode: str, scan_type: str, kind: str = "") -> bool:
    """Deep reads up to 250 pages, so it is reserved for the organisation's own sources, never a public check. Files are
    different: whoever uploads them holds them, and a folder is on the owner's own list."""
    return not (mode == "deep" and scan_type == "public" and kind != "files")


def files(mode: str | None) -> dict:
    """The limits of a files scan in this mode: those of a database, because the rows are read in the same way."""
    m = MODES[normalise(mode)]
    return {"max_values": m["db_values"], "max_cells": m["db_cells"], "time_budget_s": m["db_seconds"]}


def website(mode: str, cap_pages: int, accept: bool, preferences: bool) -> dict:
    """Website settings for a mode. Accept runs only with explicit approval; Quick never runs Accept or Preferences."""
    m = MODES[normalise(mode)]
    return {
        "page_limit": min(m["web_pages"], cap_pages),
        "max_depth": m["web_depth"],
        "time_budget_s": m["web_seconds"],
        "accept_journey": accept and "accept" in m["journeys"],
        "preferences_journey": preferences and "preferences" in m["journeys"],
        "scan_mode": normalise(mode),
    }


def label(mode: str | None, kind: str = "website") -> str:
    """The v3 name of a mode. Website and code have two: Quick and In-depth (the engine's standard mode, and older deep
    runs). A database and files keep their own three: Schema only, Standard and In-depth."""
    m = normalise(mode)
    if kind in ("database", "files"):
        return {"quick": "Schema only", "standard": "Standard", "deep": "In-depth"}[m]
    return "Quick" if m == "quick" else "In-depth"


# Time, never a page or file count, is what the New scan form promises (v3).
WEB_TIME = {
    "quick": "about 30 seconds",
    "standard": "usually 1 to 2 minutes, up to 5",
    "deep": "longer: it needs your confirmation",
}


def plan(
    mode: str, kinds, *, accept: bool = False, public: bool = False, cap_pages: int | None = None, saved: bool = False
) -> dict:
    """What will be read, skipped, kept and who sees it: shown before the user runs a scan. No page, file or value
    counts (v3): the time the scan may take is what people choose by."""
    key = normalise(mode)
    m = MODES[key]
    read, skip = [], []
    if "website" in kinds:
        read.append(f"Public pages of the site, the home page, forms and privacy notice first; {WEB_TIME[key]}")
        journeys = (
            ["before any choice", "Reject"]
            + (["Accept (you approved it)"] if accept and "accept" in m["journeys"] else [])
            + (["preferences"] if "preferences" in m["journeys"] else [])
        )
        read.append("Cookie consent tests: " + ", ".join(journeys))
        if "accept" not in m["journeys"] or not accept:
            skip.append("Clicking Accept" + ("" if "accept" in m["journeys"] else " (not in Quick mode)"))
        skip.append("Form submissions, logins, purchases and anything behind a login")
    if "repo" in kinds:
        read.append(f"The code files of the selected branch; {WEB_TIME[key]}")
        skip.append("Running any code, build script or package installer from the repository")
    if "database" in kinds:
        if m["db_values"]:
            read.append(
                "Schema, then a sample of values, the most personal tables first"
                + (" (a larger sample, spread across each table)" if key == "deep" else "")
                + ", read-only"
            )
        else:
            read.append("Schema and metadata only: no row values are read")
        skip.append("Writes, unrestricted queries and password or credential columns")
    once = "One-time: discarded when the run ends."
    if "files" in kinds:
        if m["db_values"]:
            read.append(
                "Excel, CSV, JSON, text, log, PDF and Word files: the names of the columns, then every row"
                + (", with a larger sample looked at one by one" if key == "deep" else "")
            )
        else:
            read.append("The names of the columns only: no value is read")
        skip.append("PDF, Word, pictures, e-mails and archives: they are counted, never opened")
        skip.append("Changing, moving or running a file, and following a link out of the folder")
        once = "Uploaded files stay in memory, are never written to a disk, and are removed from memory when the scan ends."
    return {
        "mode": key,
        "label": m["label"],
        "summary": m["summary"],
        "read": read,
        "skip": skip,
        "kept": "Only the report: no cookie values, form values, page copies, raw rows or credentials.",
        "who": "Only you and Admins" if public else "People with access to this source",
        "compared": (
            "Organisation source · in scope: compared with your data register and DPDP questionnaire"
            if saved
            else ("One-time check" if "files" in kinds else "External check")
            + " · DPDP Act and Rules only: not compared with your data register or DPDP questionnaire"
        ),
        "credentials": (
            "A password or token you give is saved sealed for future runs and never shown again"
            if saved and ("database" in kinds or "repo" in kinds)
            else once
        ),
        "gate": key != "quick",
    }
