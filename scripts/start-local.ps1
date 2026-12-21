# Update, install and start DPDP Guard on a Windows laptop with one command.
#
#   .\scripts\start-local.ps1            update main, install, start the app with the demo data you already have
#   .\scripts\start-local.ps1 -Reset     ...and load fresh demo data first (about 2-5 minutes)
#   .\scripts\start-local.ps1 -Tests     ...and run the fast tests before starting
#   .\scripts\start-local.ps1 -NoUpdate  skip "git pull" (work on whatever branch you are on)
#
# Safe by design: it only fast-forwards main (never resets, merges or pushes), stops only a python process
# that is using port 8000, and never asks for or stores a password. Run it from the project folder.
param([switch]$Reset, [switch]$Tests, [switch]$NoUpdate)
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
git log --oneline -1

Step "3/6 Python environment"
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) { py -3 -m venv .venv }
}
$py = (Resolve-Path ".venv\Scripts\python.exe").Path
& $py -m pip install --quiet --upgrade pip
# Hide setuptools' packaging warnings (the "!!" blocks): they are not errors. Real install errors still print.
$env:PYTHONWARNINGS = "ignore"
& $py -m pip install --quiet -e ".[dev]"
$installed = $LASTEXITCODE
Remove-Item Env:PYTHONWARNINGS
if ($installed -ne 0) { Fail "install failed. Close other windows running the app and try again." }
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
if ($Reset) {
    Step "Loading fresh demo data (about 2-5 minutes)"
    & ".venv\Scripts\dpdp-guard.exe" demo seed --reset
    if ($LASTEXITCODE -ne 0) { Fail "demo seed failed. Paste the output to Claude." }
}

Step "6/6 Starting the app: open http://127.0.0.1:8000 and press Ctrl+F5. Press Ctrl+C here to stop."
Start-Job { Start-Sleep 4; Start-Process "http://127.0.0.1:8000" } | Out-Null
& $py -m uvicorn dpdp_guard.app:app
