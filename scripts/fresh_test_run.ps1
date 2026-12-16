# ReadyTime - one clean test run with one command.
#
#   .\scripts\fresh_test_run.ps1                      (functional tests)
#   .\scripts\fresh_test_run.ps1 -Suite integration   (or: functional, integration, ui, system)
#   .\scripts\fresh_test_run.ps1 -StopAfter           (stop the test backend when the tests are done)
#
# If Windows says "running scripts is disabled", use:
#   powershell -ExecutionPolicy Bypass -File .\scripts\fresh_test_run.ps1
#
# Why: the test scripts book fixed time slots, so they must run ONCE on an EMPTY database.
# A second run on the same data finds the slots taken and fails (409 "already booked").
#
# What it does:
#   1. Stops the backend if it is running (the frontend is left alone)
#   2. Deletes and creates the test database readytime_test (your normal "readytime" database is never touched)
#   3. Starts the backend on readytime_test in a new window (it creates the tables and demo accounts)
#   4. Starts the frontend too, for the ui and system suites (they use the browser)
#   5. Runs the chosen test suite from inside testing\ and shows its summary

param(
    [ValidateSet("functional", "integration", "ui", "system")]
    [string]$Suite = "functional",
    [switch]$StopAfter
)

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent   # project root (this script is in scripts\)
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$testing = Join-Path $root "testing"
$testDb = "readytime_test"
$backendPort = 8080
$frontendPort = 5500

function Ok($text)   { Write-Host "  [OK]   $text" -ForegroundColor Green }
function Info($text) { Write-Host "  ...    $text" -ForegroundColor Cyan }
function Fail($text) { Write-Host "  [FAIL] $text" -ForegroundColor Red; exit 1 }

function Get-PortOwner($port) {
    Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique | Where-Object { $_ -gt 0 }
}

function Stop-Backend {
    $ids = @(Get-PortOwner $backendPort)
    $ids += Get-CimInstance Win32_Process -Filter "name='java.exe'" |
        Where-Object { $_.CommandLine -match 'spring-boot:run' -and $_.CommandLine -like "*$backend*" } |
        Select-Object -ExpandProperty ProcessId
    foreach ($id in ($ids | Where-Object { $_ } | Select-Object -Unique)) {
        Stop-Process -Id $id -Force -Confirm:$false -ErrorAction SilentlyContinue
        Info "stopped backend process $id"
    }
    Get-Process powershell, pwsh -ErrorAction SilentlyContinue |
        Where-Object { $_.MainWindowTitle -like "ReadyTime BACKEND*" } |
        ForEach-Object { Stop-Process -Id $_.Id -Force -Confirm:$false -ErrorAction SilentlyContinue }
    for ($i = 0; $i -lt 15 -and (Get-PortOwner $backendPort); $i++) { Start-Sleep -Seconds 1 }
    if (Get-PortOwner $backendPort) { Fail "Port $backendPort is still in use. Close that program by hand." }
}

Write-Host ""
Write-Host "=== ReadyTime fresh test run: $Suite ===" -ForegroundColor Yellow
Write-Host ""

# ---- Database login from backend\config.properties ----
$configFile = Join-Path $backend "config.properties"
if (-not (Test-Path $configFile)) { Fail "backend\config.properties is missing. Run .\run.ps1 once first." }
$config = @{}
foreach ($line in Get-Content $configFile) {
    if ($line -match '^\s*([^#=]+?)\s*=\s*(.*)$') { $config[$Matches[1]] = $Matches[2].Trim() }
}
if ($config["db.url"] -notmatch 'jdbc:postgresql://([^:/]+):?(\d*)/') { Fail "db.url in config.properties is not a PostgreSQL URL." }
$dbHost = $Matches[1]
$dbPort = if ($Matches[2]) { $Matches[2] } else { "5432" }
$dbUser = if ($config["db.user"]) { $config["db.user"] } else { "postgres" }

$psql = (Get-Command psql -ErrorAction SilentlyContinue).Source
if (-not $psql) {
    $psql = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\psql.exe", "D:\PostgreSQL\*\bin\psql.exe",
            "C:\PostgreSQL\*\bin\psql.exe" -ErrorAction SilentlyContinue |
            Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
}
if (-not $psql) { Fail "psql.exe was not found." }
if (-not (Get-Command py -ErrorAction SilentlyContinue)) { Fail "The Python launcher 'py' was not found." }

# ---- 1. Stop the backend ----
Write-Host "1. Stopping the backend"
Stop-Backend
Ok "Port $backendPort is free"

# ---- 2. Fresh test database ----
Write-Host "2. Fresh database '$testDb'"
$env:PGPASSWORD = $config["db.password"]
& $psql -U $dbUser -h $dbHost -p $dbPort -w -d postgres -q -c "DROP DATABASE IF EXISTS $testDb WITH (FORCE);"
if ($LASTEXITCODE -ne 0) { Fail "Could not delete $testDb. Check db.user / db.password in backend\config.properties." }
& $psql -U $dbUser -h $dbHost -p $dbPort -w -d postgres -q -c "CREATE DATABASE $testDb;"
if ($LASTEXITCODE -ne 0) { Fail "Could not create $testDb." }
Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
Ok "Database '$testDb' is empty (tables and demo accounts are created when the backend starts)"

# ---- 3. Backend on the test database ----
Write-Host "3. Starting the backend on '$testDb' (new window)"
$dbUrl = "jdbc:postgresql://${dbHost}:${dbPort}/$testDb"
# the console output is also saved as evidence\logs\backend-build-<commit>.log (ST-17 checks it for passwords)
$evidence = if ($env:RT_EVIDENCE) { $env:RT_EVIDENCE } else { Join-Path $root "..\final-project\final-report\evidence" }
$logDir = Join-Path $evidence "logs"
New-Item -ItemType Directory -Force $logDir | Out-Null
$build = (git -C $root rev-parse --short HEAD 2>$null)
if (-not $build) { $build = "unknown" }
$backendLog = Join-Path $logDir "backend-build-$build.log"
# only the frontend's address may call the API (IT-14 checks this); the backend window inherits this setting
if (-not $env:CORS_ORIGIN) { $env:CORS_ORIGIN = "http://localhost:$frontendPort" }
Start-Process powershell -WorkingDirectory $backend -ArgumentList "-NoExit", "-Command",
    "`$host.UI.RawUI.WindowTitle = 'ReadyTime BACKEND - TEST DATABASE $testDb'; `$env:DB_URL = '$dbUrl'; .\mvnw.cmd spring-boot:run 2>&1 | Tee-Object -FilePath '$backendLog'"
$ready = $false
for ($i = 0; $i -lt 300 -and -not $ready; $i++) {
    Start-Sleep -Seconds 1
    try {
        Invoke-WebRequest "http://localhost:$backendPort/api/me" -UseBasicParsing -TimeoutSec 2 | Out-Null
        $ready = $true
    } catch {
        if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 401) { $ready = $true }
    }
}
if (-not $ready) { Fail "The backend did not start. Look at the BACKEND window for the error." }
Ok "Backend: http://localhost:$backendPort/api  (database $testDb; log $backendLog)"

# ---- 4. Frontend (browser suites only) ----
if ($Suite -in @("ui", "system")) {
    Write-Host "4. Frontend (needed by the $Suite suite)"
    if (Get-PortOwner $frontendPort) {
        Ok "Frontend already running: http://localhost:$frontendPort"
    } else {
        Start-Process powershell -WorkingDirectory $frontend -ArgumentList "-NoExit", "-Command",
            "`$host.UI.RawUI.WindowTitle = 'ReadyTime FRONTEND (close to stop)'; npm run dev"
        for ($i = 0; $i -lt 120 -and -not (Get-PortOwner $frontendPort); $i++) { Start-Sleep -Seconds 1 }
        if (-not (Get-PortOwner $frontendPort)) { Fail "The frontend did not start. Look at the FRONTEND window." }
        Ok "Frontend: http://localhost:$frontendPort"
    }
} else {
    Write-Host "4. Frontend: not needed for the $Suite suite"
}

# ---- 5. Run the tests (from inside testing\, so 'build under test' shows the commit) ----
Write-Host "5. Running ${Suite}_tests.py"
Write-Host ""
$env:RT_DB = $testDb
Push-Location $testing
try {
    py "${Suite}_tests.py"
    $testExit = $LASTEXITCODE
} finally {
    Pop-Location
}

Write-Host ""
if ($StopAfter) {
    Write-Host "Stopping the test backend (-StopAfter)"
    Stop-Backend
    Ok "Backend stopped"
} else {
    Info "The backend is still running on '$testDb'. Use .\scripts\stop.ps1, then .\run.ps1 to go back to your normal data."
}
Info "Results: final-project\final-report\evidence\$Suite-log.txt and $Suite-results.json (the newest run is at the bottom)"
Write-Host ""
exit $testExit
