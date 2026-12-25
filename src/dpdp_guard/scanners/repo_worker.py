"""File-reading worker for big repository scans: `python -m dpdp_guard.scanners.repo_worker`.

It runs only this module, never the caller's script, so starting it is safe from any program on any OS. Input on
stdin: one JSON object {"root": folder, "files": [path, ...]}. Output on stdout: {"ready": true} once it has started,
then one JSON line per file, in input order, holding what repo._analyse_file returns (masked evidence only: identifier values never leave the worker), or
{"error": "<exception type>"} for a file that could not be analysed.
"""

import json
import sys
from pathlib import Path


def main() -> None:
    from dpdp_guard.scanners.repo import _analyse_file, _names_in_code
    from dpdp_guard.validators import detect_all

    job = json.loads(sys.stdin.read() or "{}")
    root = Path(job["root"])
    out = sys.stdout
    _names_in_code(job.get("own") or "[]")  # the word lists, so that the first file does not wait for them
    list(
        detect_all("order 1234567890")
    )  # and the patterns: on a busy computer they alone took longer than one file may take
    out.write('{"ready": true}\n')
    out.flush()
    for f in job.get("files", []):
        try:
            res = _analyse_file(root, Path(f), job.get("own") or "[]")
        except Exception as e:  # reported to the scan, which then fails visibly
            res = {"error": type(e).__name__}
        out.write(json.dumps(res) + "\n")
        out.flush()  # at once: the scan waits only a limited time for each file


if __name__ == "__main__":
    main()
