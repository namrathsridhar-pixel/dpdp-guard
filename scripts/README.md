# Scripts

| Script | What it does |
|---|---|
| `demo.ps1` / `demo.sh` | Start the demo (add `-Reset` / `--reset` to seed it again first) |
| `check.sh` | Lint, format check, type check and fast tests, as CI runs them (`--all` adds slow tests) |
| `refresh-accuracy.sh` | Re-run the tuning corpus and refresh `src/dpdp_guard/accuracy.json` (keeps the blind result) |
