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

$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$runtimeDir = Join-Path $root ".runtime"
$logDirAbs = Join-Path $root $LogDir

New-Item -ItemType Directory -Force -Path $runtimeDir | Out-Null
New-Item -ItemType Directory -Force -Path $logDirAbs | Out-Null

function Test-ProcessAlive {
  param([string]$PidFile)
  if (-not (Test-Path $PidFile)) { return $false }
  $pidValue = (Get-Content $PidFile -Raw).Trim()
  if (-not $pidValue) { return $false }
  $proc = Get-Process -Id $pidValue -ErrorAction SilentlyContinue
  return $null -ne $proc
}

function Start-ManagedProcess {
  param(
    [string]$Name,
    [string]$Exe,
    [string]$ProcArgs,
    [string]$PidFile
  )

  if (Test-ProcessAlive -PidFile $PidFile) {
    Write-Host "$Name already running. pid=$((Get-Content $PidFile -Raw).Trim())"
    return
  }

  $stdout = Join-Path $logDirAbs "$Name.out.log"
  $stderr = Join-Path $logDirAbs "$Name.err.log"
  $proc = Start-Process -FilePath $Exe -ArgumentList $ProcArgs -WorkingDirectory $root -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput $stdout -RedirectStandardError $stderr
  Set-Content -Path $PidFile -Value $proc.Id -Encoding ascii
  Write-Host "$Name started. pid=$($proc.Id)"
}

function Assert-Command {
  param([string]$CommandName)
  $cmd = Get-Command $CommandName -ErrorAction SilentlyContinue
  if ($null -eq $cmd) {
    throw "Command not found: $CommandName"
  }
}

Assert-Command -CommandName $PythonPath
if (-not $NoNgrok) {
  Assert-Command -CommandName $NgrokPath
}

$publicPidFile = Join-Path $runtimeDir "public.pid"
$adminPidFile = Join-Path $runtimeDir "admin.pid"
$ngrokPidFile = Join-Path $runtimeDir "ngrok.pid"

Start-ManagedProcess -Name "public" -Exe $PythonPath -ProcArgs "scripts/start_public.py" -PidFile $publicPidFile
Start-ManagedProcess -Name "admin" -Exe $PythonPath -ProcArgs "scripts/start_admin.py" -PidFile $adminPidFile

if (-not $NoNgrok) {
  if (-not $NgrokDomain) {
    $NgrokDomain = $env:NGROK_DOMAIN
  }
  $ngrokArgs = "http $PublicPort"
  if ($NgrokDomain) {
    $ngrokArgs = "$ngrokArgs --domain=$NgrokDomain"
  }
  Start-ManagedProcess -Name "ngrok" -Exe $NgrokPath -ProcArgs $ngrokArgs -PidFile $ngrokPidFile
}

Write-Host ""
Write-Host "All requested services started."
Write-Host "Public webhook target: http://127.0.0.1:$PublicPort/feishu/webhook"
Write-Host "Admin local API: http://127.0.0.1:$AdminPort/admin/health"
if (-not $NoNgrok) {
  Write-Host "Ngrok dashboard: http://127.0.0.1:4040"
  Start-Sleep -Seconds 1
  try {
    $tunnels = (Invoke-RestMethod "http://127.0.0.1:4040/api/tunnels").tunnels
    $httpsTunnel = $tunnels | Where-Object { $_.proto -eq "https" } | Select-Object -First 1
    if ($httpsTunnel) {
      $publicUrl = $httpsTunnel.public_url
      Write-Host "Ngrok public URL: $publicUrl"
      Write-Host "Feishu callback URL: $publicUrl/feishu/webhook"
    } else {
      Write-Host "Ngrok tunnel not ready yet. Check dashboard after a few seconds."
    }
  } catch {
    Write-Host "Unable to query ngrok API now. Check: http://127.0.0.1:4040"
  }
}
Write-Host "Logs directory: $logDirAbs"
