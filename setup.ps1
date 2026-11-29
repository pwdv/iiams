# IIAMS - one-shot project setup (Windows PowerShell)
#
# Usage (run from the project root, next to manage.py):
#   .\setup.ps1               # SQLite, packages installed directly with pip
#   .\setup.ps1 -Postgres     # PostgreSQL on this machine (must already be running)
#   .\setup.ps1 -Docker       # Docker Compose: Postgres + Mosquitto + web (no pip needed)
#   .\setup.ps1 -NoSeed       # skip demo data
#
# If scripts are blocked:  Set-ExecutionPolicy -Scope Process Bypass
# Existing .env files are never overwritten.
param(
    [switch]$Postgres,
    [switch]$Docker,
    [switch]$NoSeed
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Say($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Fail($msg) { Write-Host "ERROR: $msg" -ForegroundColor Red; exit 1 }

if (-not (Test-Path manage.py)) { Fail "manage.py not found. Run this script from the project root." }

$Mode = "sqlite"
if ($Postgres) { $Mode = "postgres" }
if ($Docker)   { $Mode = "docker" }

# ---------- find a usable Python (3.10+; 3.12 recommended) ----------
$PyCmd = $null
$candidates = @(
    @("py", "-3.12"), @("py", "-3.13"), @("py", "-3.11"), @("py", "-3"),
    @("python3"), @("python")
)
foreach ($c in $candidates) {
    if (-not (Get-Command $c[0] -ErrorAction SilentlyContinue)) { continue }
    $extra = @(); if ($c.Length -gt 1) { $extra = $c[1..($c.Length - 1)] }
    & $c[0] @extra -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) { $PyCmd = $c; break }
}
if (-not $PyCmd) { Fail "Python 3.10+ is required (3.12 recommended). Install it from python.org and tick 'Add to PATH'." }
$PyExe = $PyCmd[0]
$PyArgs = @(); if ($PyCmd.Length -gt 1) { $PyArgs = $PyCmd[1..($PyCmd.Length - 1)] }

function Invoke-Py {
    $exe = $script:PyExe
    $pre = $script:PyArgs
    & $exe @pre @args
}
$PyText = (@($PyExe) + $PyArgs) -join " "

function Set-EnvValue($key, $value) {
    $text = Get-Content .env -Raw
    $line = "$key=$value"
    if ($text -match "(?m)^$([regex]::Escape($key))=.*$") {
        $text = [regex]::Replace($text, "(?m)^$([regex]::Escape($key))=.*$", { param($m) $line })
    } else {
        $text = $text.TrimEnd() + "`n" + $line + "`n"
    }
    Set-Content .env -Value $text -NoNewline -Encoding utf8
}

# ---------- .env ----------
Say "Preparing .env"
if (Test-Path .env) {
    Write-Host ".env already exists - leaving it untouched."
} else {
    if (-not (Test-Path .env.example)) { Fail ".env.example is missing." }
    Copy-Item .env.example .env
    $bytes = New-Object byte[] 48
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $secret = [Convert]::ToBase64String($bytes).Replace("+", "-").Replace("/", "_").TrimEnd("=")
    Set-EnvValue "SECRET_KEY" $secret
    if ($Mode -eq "sqlite") { Set-EnvValue "DB_ENGINE" "sqlite" }
    Write-Host "Created .env (mode: $Mode) with a freshly generated SECRET_KEY."
}

# ---------- Docker mode ----------
if ($Mode -eq "docker") {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Fail "Docker is not installed." }
    Say "Starting the Docker stack (Ctrl+C to stop)"
    Write-Host "App will be at http://127.0.0.1:8000/ - demo passwords are printed in the logs on first run."
    docker compose up --build
    exit $LASTEXITCODE
}

# ---------- dependencies ----------
Say "Installing dependencies"
Invoke-Py -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { Fail "Dependency installation failed (see the error above). You can use -Docker instead." }

# ---------- database ----------
Say "Applying migrations"
Invoke-Py manage.py migrate --noinput
if ($LASTEXITCODE -ne 0) { Fail "Migrations failed. In -Postgres mode make sure PostgreSQL is running and .env matches it." }

if (-not $NoSeed) {
    Invoke-Py manage.py shell -c "from django.conf import settings; raise SystemExit(0 if settings.SEED_DEMO_DATA else 1)"
    if ($LASTEXITCODE -eq 0) {
        Say "Seeding demo data (SAVE the passwords printed below - they are shown only once)"
        Invoke-Py manage.py seed_demo
        Invoke-Py manage.py seed_users
    }
}

# ---------- done ----------
Write-Host @"

Setup complete.

Run the web app:
  $PyText manage.py runserver 127.0.0.1:8000
  -> http://127.0.0.1:8000/

Run the tests:
  `$env:DB_ENGINE = "sqlite"
  $PyText manage.py collectstatic --noinput
  $PyText manage.py test

Full simulation (business + IoT/MQTT) needs an MQTT broker and a bash shell
(start_iiams.sh) - on Windows the easiest route is:  .\setup.ps1 -Docker
"@
