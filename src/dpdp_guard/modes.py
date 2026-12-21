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
        "web_seconds": 60,
        "journeys": ("before_choice", "reject"),
        "repo_files": 500,
        "repo_seconds": 90,
        "db_values": 0,
        "db_cells": 0,
        "db_seconds": 60,
        "summary": "Screening only: key pages, metadata and priority code. No release decision.",
    },
    "standard": {
        "label": "Standard",
        "web_pages": 50,
        "web_depth": 4,
        "web_seconds": 180,
        "journeys": ("before_choice", "reject", "accept", "preferences"),
        "repo_files": 10_000,
        "repo_seconds": 300,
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


def allowed(mode: str, scan_type: str) -> bool:
    """Deep reads up to 250 pages, so it is reserved for the organisation's own sources, never a public check."""
    return not (mode == "deep" and scan_type == "public")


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


def plan(mode: str, kinds, *, accept: bool = False, public: bool = False, cap_pages: int | None = None) -> dict:
    """What will be read, skipped, kept and who sees it: shown before the user runs a scan."""
    key = normalise(mode)
    m = MODES[key]
    pages = min(m["web_pages"], cap_pages) if cap_pages else m["web_pages"]
    read, skip = [], []
    if "website" in kinds:
        read.append(f"Up to {pages} public pages, link depth {m['web_depth']}, {m['web_seconds']} s at most")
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
        read.append(f"Up to {m['repo_files']:,} files of the selected branch, {m['repo_seconds']} s at most")
        skip.append("Running any code, build script or package installer from the repository")
    if "database" in kinds:
        if m["db_values"]:
            read.append(
                f"Schema, then up to {m['db_values']:,} values per selected column ({m['db_cells']:,} at most), read-only"
            )
        else:
            read.append("Schema and metadata only: no row values are read")
        skip.append("Writes, unrestricted queries and password or credential columns")
    return {
        "mode": key,
        "label": m["label"],
        "summary": m["summary"],
        "read": read,
        "skip": skip,
        "kept": "Only the report: no cookie values, form values, page copies, raw rows or credentials.",
        "who": "Only you and Admins" if public else "People with access to this source",
        "credentials": "One-time: discarded when the run ends.",
        "gate": key != "quick",
    }
