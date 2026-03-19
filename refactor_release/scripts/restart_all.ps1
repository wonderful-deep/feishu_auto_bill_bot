param(
  [string]$PythonPath = "python",
  [string]$NgrokPath = "ngrok",
  [string]$NgrokDomain = "",
  [int]$PublicPort = 8000,
  [int]$AdminPort = 8001,
  [string]$LogDir = "logs",
  [switch]$NoNgrok
)

$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$stopScript = Join-Path $scriptDir "stop_all.ps1"
$startScript = Join-Path $scriptDir "start_all.ps1"

if (-not (Test-Path $stopScript)) {
  throw "Missing script: $stopScript"
}
if (-not (Test-Path $startScript)) {
  throw "Missing script: $startScript"
}

Write-Host "Stopping services..."
powershell -ExecutionPolicy Bypass -File $stopScript

Start-Sleep -Seconds 1

Write-Host "Starting services..."
$args = @(
  "-ExecutionPolicy", "Bypass",
  "-File", $startScript,
  "-PythonPath", $PythonPath,
  "-NgrokPath", $NgrokPath,
  "-PublicPort", $PublicPort,
  "-AdminPort", $AdminPort,
  "-LogDir", $LogDir
)
if ($NgrokDomain) {
  $args += @("-NgrokDomain", $NgrokDomain)
}
if ($NoNgrok) {
  $args += "-NoNgrok"
}
powershell @args

