# Seed (once) and start the demo on Windows PowerShell: .\scripts\demo.ps1 [-Reset]
param([switch]$Reset)
$env:DPDP_LOCAL_LOGIN = "1"
$env:DPDP_DEMO_SITE = "1"
$env:DPDP_DB_ALLOWED_HOSTS = "127.0.0.1"
if ($Reset) { dpdp-guard demo seed --reset }
python -m uvicorn dpdp_guard.app:app
