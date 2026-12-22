# Scripts

| Script | What it does |
|---|---|
| `demo.ps1` / `demo.sh` | Start the demo (add `-Reset` / `--reset` to seed it again first) |
| `start-local.ps1` | Windows: update `main`, install, free port 8000 and start the app in one command (`-Reset` fresh demo data, `-SkipWebsite` with -Reset for a reset in under a minute, `-Tests` fast tests first, `-NoUpdate` skip the pull) |
| `check.sh` | Lint, format check, type check and fast tests, as CI runs them (`--all` adds slow tests) |
| `refresh-accuracy.sh` | Re-run the tuning corpus and refresh `src/dpdp_guard/accuracy.json` (keeps the blind result) |
