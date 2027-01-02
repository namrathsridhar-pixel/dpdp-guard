# Security policy

DPDP Guard handles sensitive material: database credentials, repository tokens and evidence about personal data.
We take reports seriously.

## Reporting a vulnerability

Please **do not open a public issue**. Use GitHub's private vulnerability reporting:
**Security → Report a vulnerability** on this repository
(https://github.com/namrathsridhar-pixel/dpdp-guard/security/advisories/new).

Include what you found, how to reproduce it, and the impact you expect. Do not include real personal data or
real credentials; synthetic examples are enough. We aim to acknowledge within 5 working days and to agree a fix and
disclosure date with you.

## Supported versions

Only the latest release and the default branch receive security fixes.

## Design rules we hold ourselves to

- Never store or log personal values, cookie values, credentials, query strings, raw HTML or raw network bodies.
- Saved database passwords and tokens are sealed and write-only; they are never shown again.
- The website scanner refuses private, local and metadata addresses (the narrow demo-mode exemption is documented in
  `src/dpdp_guard/scanners/website.py`). `DPDP_ALLOW_PRIVATE=1` exists for tests only.
- Database scans use a read-only session with statement and lock timeouts. With "Required", no user name or password is sent before
  the line is encrypted. A saved password never goes over a less safe line than the one it was saved for.
- The access of a connected GitHub or GitLab account goes only to the exact server and port it was made for, in a header, over an
  encrypted line with a checked certificate. No redirect is followed with it. It is in no address, command, log, page or export.
- Only servers on a list are contacted, one list for databases and one for code. The lists compare names, not addresses: who controls
  the name of an allowed server can point it elsewhere.
- Uploaded files stay in memory, are never written to a disk, and are gone when the scan ends. A folder is read only when
  the owner of the installation put it on the list, and no page shows its path.
- Scanned code is never executed.
- Each scan runs in a process of its own. It gets what it needs through a pipe, not the keys of the app. Stop ends it with everything it
  started. It has a limit of memory and of disk (the limit of memory is not kept on macOS).
- Every connection of the scan browser passes one place that looks up the address once, refuses everything inside a network, and
  connects to exactly that address. Where a company proxy makes the connection, that proxy looks the name up again.
- The audit log is numbered and sealed with the key of the server. Who has the database and the key can still write a new log; an
  older evidence pack then shows the difference.
- With the sign-in of a company only its own organisation comes in, and people are known by the ID of the service, never by an address.
