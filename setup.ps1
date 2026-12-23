$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$store = Join-Path $env:LOCALAPPDATA 'MassageStudioBT51'
$env:STUDIO_ENV = Join-Path $store '.env'
$python = '.venv\Scripts\python.exe'
if (!(Test-Path $python)) { py -3.14 -m venv .venv }
& $python -m pip install -r requirements.txt
if ($LASTEXITCODE) {throw 'pip failed'}
& $python local.py setup
if ($LASTEXITCODE) {throw 'Database setup failed'}
