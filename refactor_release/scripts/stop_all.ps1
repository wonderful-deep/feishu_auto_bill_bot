param(
  [switch]$KeepPidFiles
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$runtimeDir = Join-Path $root ".runtime"

function Stop-ManagedProcess {
  param(
    [string]$Name,
    [string]$PidFile
  )
  if (-not (Test-Path $PidFile)) {
    Write-Host "$Name not running (pid file missing)."
    return
  }
  $pidValue = (Get-Content $PidFile -Raw).Trim()
  if ($pidValue) {
    $proc = Get-Process -Id $pidValue -ErrorAction SilentlyContinue
    if ($null -ne $proc) {
      Stop-Process -Id $pidValue -Force
      Write-Host "$Name stopped. pid=$pidValue"
    } else {
      Write-Host "$Name already stopped. pid=$pidValue"
    }
  }
  if (-not $KeepPidFiles) {
    Remove-Item $PidFile -ErrorAction SilentlyContinue
  }
}

Stop-ManagedProcess -Name "ngrok" -PidFile (Join-Path $runtimeDir "ngrok.pid")
Stop-ManagedProcess -Name "admin" -PidFile (Join-Path $runtimeDir "admin.pid")
Stop-ManagedProcess -Name "public" -PidFile (Join-Path $runtimeDir "public.pid")

