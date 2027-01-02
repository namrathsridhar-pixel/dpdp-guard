# Update, install and start DPDP Guard on a Windows laptop with one command.
#
#   .\scripts\start-local.ps1            update main, install, start the app with the demo data you already have
#   .\scripts\start-local.ps1 -Reset     ...and load fresh demo sources and scans first (about 2-5 minutes).
#                                        The records of the made-up school are filled in too: activities, vendors,
#                                        notices, policies, two requests and one exercise.
#   .\scripts\start-local.ps1 -Reset -SkipWebsite   ...the same in under a minute: skips the 6 browser scans of
#                                        the demo website history (website scans still work from the app)
#   .\scripts\start-local.ps1 -Tests     ...and run the fast tests before starting
#   .\scripts\start-local.ps1 -NoUpdate  skip "git pull" (work on whatever branch you are on)
#   .\scripts\start-local.ps1 -Postgres  ...and start the local PostgreSQL first (port 55432) if it is not running.
#                                        -PgHome sets its folder (default: the folder pgsql in your user folder); the log is
#                                        log.txt next to its data folder. No password is asked for or used.
#
# Safe by design: it only fast-forwards main (never resets, merges or pushes), stops only a python process
# that is using port 8000, and never asks for or stores a password. Run it from the project folder.
param([switch]$Reset, [switch]$SkipWebsite, [switch]$Tests, [switch]$NoUpdate, [switch]$Postgres, [string]$PgHome = "$env:USERPROFILE\pgsql")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Fail($text) { Write-Host "STOPPED: $text" -ForegroundColor Red; exit 1 }

Step "1/6 Project folder: $(Get-Location)"

if (-not $NoUpdate) {
    Step "2/6 Updating main from GitHub"
    $branch = (git branch --show-current).Trim()
    if ($branch -ne "main") { Fail "you are on branch '$branch'. Run: git switch main   (or add -NoUpdate)" }
    if (git status --porcelain --untracked-files=no) { Fail "you have unsaved changes (git status). Commit them on a branch first." }
    git fetch origin
    git pull --ff-only origin main
    if ($LASTEXITCODE -ne 0) { Fail "main could not be updated without merging. Paste this output to Claude." }
} else { Step "2/6 Skipping update (-NoUpdate)" }
if ((Test-Path ".git") -and (Get-Command git -ErrorAction SilentlyContinue)) { git log --oneline -1 }

Step "3/6 Python environment"
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
        Fail "Python was not found. Install Python 3.12 from python.org (choose 'Install for me only', no admin rights needed) and start again."
    }
    py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) { py -3 -m venv .venv }
}
$py = (Resolve-Path ".venv\Scripts\python.exe").Path
& $py -m pip install --quiet --upgrade pip
& $py -m pip install --quiet -e ".[dev]"
if ($LASTEXITCODE -ne 0) { Fail "install failed. Close other windows running the app and try again." }
& $py -m playwright install chromium | Out-Null
$loaded = & $py -c "import dpdp_guard; print(dpdp_guard.__file__)"
if (-not $loaded.StartsWith((Get-Location).Path)) { Fail "Python loads the app from $loaded, not this folder." }
Write-Host "App code: $loaded"

if ($Tests) {
    Step "4/6 Fast tests (about 3 minutes)"
    & $py -m pytest -m "not slow" -q
    if ($LASTEXITCODE -ne 0) { Fail "some tests failed. Paste the summary to Claude." }
} else { Step "4/6 Skipping tests (add -Tests to run them)" }

Step "5/6 Freeing port 8000"
Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
    $p = Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue
    if ($p -and $p.ProcessName -match "^python") { Write-Host "Stopping old app (process $($p.Id))"; Stop-Process -Id $p.Id -Force }
    elseif ($p) { Fail "port 8000 is used by '$($p.ProcessName)', not by DPDP Guard. Close it first." }
}

$env:DPDP_DEMO_SITE = "1"
$env:DPDP_LOCAL_LOGIN = "1"
$env:DPDP_DB_ALLOWED_HOSTS = "127.0.0.1"
$env:DPDP_DEMO_ROLES = "1"
# "Load demo" on the Database tab starts a private demo server with these programs; it never touches your own data folder
if (Test-Path (Join-Path $PgHome "bin\initdb.exe")) { $env:DPDP_DEMO_PG_HOME = $PgHome }
if ($Reset) {
    if ($SkipWebsite) {
        Step "Loading fresh demo data without the website history (under a minute)"
        & ".venv\Scripts\dpdp-guard.exe" demo seed --reset --no-website
    } else {
        Step "Loading fresh demo data: 14 scans, 6 of them in a browser (about 2-5 minutes; add -SkipWebsite for under a minute)"
        & ".venv\Scripts\dpdp-guard.exe" demo seed --reset
    }
    if ($LASTEXITCODE -ne 0) { Fail "demo seed failed. Paste the output to Claude." }
}

if ($Postgres) {
    Step "Local PostgreSQL on port 55432"
    $pgCtl = Join-Path $PgHome "bin\pg_ctl.exe"
    $pgData = Join-Path $PgHome "data"
    if (-not (Test-Path $pgCtl)) { Fail "pg_ctl.exe was not found in $PgHome\bin. Use -PgHome to point at the PostgreSQL folder." }
    if (-not (Test-Path $pgData)) { Fail "the data folder $pgData does not exist." }
    & $pgCtl status -D $pgData | Out-Null
    if ($LASTEXITCODE -eq 0) {
        Write-Host "Already running."
    } elseif (Get-NetTCPConnection -LocalPort 55432 -State Listen -ErrorAction SilentlyContinue) {
        Write-Host "Port 55432 is already in use by another server; leaving it as it is."
    } else {
        # -w waits until the server accepts connections. Only the port is passed: no user name or password.
        & $pgCtl start -D $pgData -o "-p 55432" -l (Join-Path $PgHome "log.txt") -w
        if ($LASTEXITCODE -ne 0) { Fail "PostgreSQL did not start. Read $(Join-Path $PgHome 'log.txt')." }
    }
}

Step "6/6 Starting the app: open http://127.0.0.1:8000 and press Ctrl+F5. Press Ctrl+C here to stop."
Start-Job { Start-Sleep 4; Start-Process "http://127.0.0.1:8000" } | Out-Null
& $py -m uvicorn dpdp_guard.app:app
