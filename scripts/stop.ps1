# ReadyTime - stop the whole project with one command (the opposite of run.ps1).
#
#   .\scripts\stop.ps1
#
# If Windows says "running scripts is disabled", use:
#   powershell -ExecutionPolicy Bypass -File .\scripts\stop.ps1
#
# What it does:
#   1. Stops the Spring Boot backend (the program on port 8080 and the Maven process that started it)
#   2. Stops the React frontend (the Vite program on port 5500)
#   3. Closes the BACKEND and FRONTEND windows opened by run.ps1, if they are still open
# PostgreSQL is NOT stopped: it is a Windows service other projects may use.

$backend = Join-Path (Split-Path $PSScriptRoot -Parent) "backend"   # this script is in scripts\
$backendPort = 8080
$frontendPort = 5500

function Ok($text)   { Write-Host "  [OK]   $text" -ForegroundColor Green }
function Info($text) { Write-Host "  ...    $text" -ForegroundColor Cyan }

# Process ids listening on a port (IPv4 or IPv6).
function Get-PortOwner($port) {
    Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique |
        Where-Object { $_ -gt 0 }
}

function Stop-Ids($ids, $what) {
    foreach ($id in $ids) {
        $p = Get-Process -Id $id -ErrorAction SilentlyContinue
        if ($p) {
            Stop-Process -Id $id -Force -Confirm:$false -ErrorAction SilentlyContinue
            Info "stopped $what ($($p.ProcessName), id $id)"
        }
    }
}

Write-Host ""
Write-Host "=== Stopping ReadyTime ===" -ForegroundColor Yellow
Write-Host ""

# ---- 1. Backend ----
Write-Host "1. Backend (port $backendPort)"
$ids = @(Get-PortOwner $backendPort)
# The Maven launcher of "mvnw spring-boot:run" for THIS project does not listen on the port, find it by its command line
$maven = Get-CimInstance Win32_Process -Filter "name='java.exe'" |
    Where-Object { $_.CommandLine -match 'spring-boot:run' -and $_.CommandLine -like "*$backend*" } |
    Select-Object -ExpandProperty ProcessId
$ids = @($ids) + @($maven) | Where-Object { $_ } | Select-Object -Unique
if ($ids) { Stop-Ids $ids "backend" } else { Info "the backend was not running" }

# ---- 2. Frontend ----
Write-Host "2. Frontend (port $frontendPort)"
$ids = @(Get-PortOwner $frontendPort)
if ($ids) { Stop-Ids $ids "frontend" } else { Info "the frontend was not running" }

# ---- 3. Windows opened by run.ps1 ----
Write-Host "3. Windows opened by run.ps1"
$windows = Get-Process powershell, pwsh -ErrorAction SilentlyContinue |
    Where-Object { $_.MainWindowTitle -like "ReadyTime BACKEND*" -or $_.MainWindowTitle -like "ReadyTime FRONTEND*" }
if ($windows) {
    foreach ($w in $windows) {
        Stop-Process -Id $w.Id -Force -Confirm:$false -ErrorAction SilentlyContinue
        Info "closed window '$($w.MainWindowTitle)'"
    }
} else {
    Info "no ReadyTime windows found (close them by hand if they are still open)"
}

# ---- Check ----
Start-Sleep -Seconds 2
Write-Host ""
$still = @()
if (Get-PortOwner $backendPort)  { $still += $backendPort }
if (Get-PortOwner $frontendPort) { $still += $frontendPort }
if ($still) {
    Write-Host "  [FAIL] Port(s) $($still -join ', ') still in use. Close that program by hand." -ForegroundColor Red
    exit 1
}
Ok "ReadyTime is stopped: ports $backendPort and $frontendPort are free"
Write-Host ""
