# ReadyTime - watch the browser tests run slowly in Google Chrome. Run from the project root:
#
#   .\scripts\watch_browser_tests.ps1                 (integration screens: IT-03, IT-04, FT-67, IT-12)
#   .\scripts\watch_browser_tests.ps1 -All            (all 40 browser tests - takes much longer)
#   .\scripts\watch_browser_tests.ps1 -SlowMo 1200    (slower: 1.2 s between actions; default 700 ms)
#   .\scripts\watch_browser_tests.ps1 -NoReset        (skip the fresh database - only if you have not run tests on it yet)
#
# If Windows says "running scripts is disabled", use:
#   powershell -ExecutionPolicy Bypass -File .\scripts\watch_browser_tests.ps1
#
# What it does:
#   1. Fresh test database + backend + the API integration tests (via scripts\fresh_test_run.ps1)
#      The tests book fixed time slots, so they need an unused database or they fail with "already booked".
#   2. Starts the frontend on port 5500 if it is not running yet
#   3. Opens Chrome and runs the browser tests slowly so you can follow each step
#
# Results: final-project\final-report\evidence\ui-log.txt and screenshots\ (the submission folder is not touched).
# When finished: .\scripts\stop.ps1 stops the test backend; close the FRONTEND window.

param(
    [switch]$All,
    [int]$SlowMo = 700,
    [switch]$NoReset
)

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent   # project root (this script is in scripts\)
$frontend = Join-Path $root "frontend"
$testing = Join-Path $root "testing"
$frontendPort = 5500

function Ok($text)   { Write-Host "  [OK]   $text" -ForegroundColor Green }
function Fail($text) { Write-Host "  [FAIL] $text" -ForegroundColor Red; exit 1 }
function Listening($port) { [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) }

# ---- 1. Fresh database, backend and API integration tests ----
if (-not $NoReset) {
    Write-Host ""
    Write-Host "=== Step 1: fresh database and backend ===" -ForegroundColor Yellow
    $env:CORS_ORIGIN = "http://localhost:5500"   # needed for IT-14 (CORS) to pass
    & (Join-Path $PSScriptRoot "fresh_test_run.ps1") -Suite integration
    if (-not (Listening 8080)) { Fail "The backend is not running. Look at the BACKEND window." }
} elseif (-not (Listening 8080)) {
    Fail "The backend is not running. Run without -NoReset, or start it with scripts\fresh_test_run.ps1 first."
}

# ---- 2. Frontend ----
Write-Host ""
Write-Host "=== Step 2: frontend ===" -ForegroundColor Yellow
if (Listening $frontendPort) {
    Ok "Frontend already running: http://localhost:$frontendPort"
} else {
    Start-Process powershell -WorkingDirectory $frontend -ArgumentList "-NoExit", "-Command",
        "`$host.UI.RawUI.WindowTitle = 'ReadyTime FRONTEND (close to stop)'; npm run dev"
    for ($i = 0; $i -lt 120 -and -not (Listening $frontendPort); $i++) { Start-Sleep -Seconds 1 }
    if (-not (Listening $frontendPort)) { Fail "The frontend did not start. Look at the FRONTEND window." }
    Ok "Frontend: http://localhost:$frontendPort"
}

# ---- 3. Browser tests in a visible, slowed-down Chrome ----
Write-Host ""
Write-Host "=== Step 3: browser tests in Chrome (pause $SlowMo ms between actions) ===" -ForegroundColor Yellow
$env:RT_DB = "readytime_test"
$env:RT_HEADED = "1"            # show the browser window
$env:RT_SLOWMO = "$SlowMo"      # pause between actions
$env:RT_CHANNEL = "chrome"      # use the installed Google Chrome

if ($All) { $tests = @() } else { $tests = @("ui_it03", "ui_it04", "ui_ft67", "ui_it12") }   # FT-67 must run before IT-12

Push-Location $testing
try {
    py ui_tests.py @tests
    $testExit = $LASTEXITCODE
} finally {
    Pop-Location
    Remove-Item Env:RT_HEADED, Env:RT_SLOWMO, Env:RT_CHANNEL -ErrorAction SilentlyContinue
}

Write-Host ""
Write-Host "Done. Results: final-project\final-report\evidence\ui-log.txt" -ForegroundColor Cyan
Write-Host "To stop: .\scripts\stop.ps1 (backend) and close the FRONTEND window." -ForegroundColor Cyan
exit $testExit
