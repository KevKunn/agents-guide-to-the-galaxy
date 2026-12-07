<#
.SYNOPSIS
  Starts one app host (a built .exe or .dll) on its own port, configured through environment variables only,
  and records its PIDs so -Stop can end exactly those processes.
.EXAMPLE
  ./start-hosts.ps1 -Name before -Source C:\work\base-export\App\bin\Release\net8.0 -Exe App.dll -Port 8181 `
    -Env @{ ConnectionStrings__Default = 'Server=...;Database=App_before;...'; ASPNETCORE_ENVIRONMENT = 'Development' }
  ./start-hosts.ps1 -Name before -Stop
#>
param(
  [Parameter(Mandatory)][string]$Name,
  [string]$Source,
  [string]$Exe,
  [int]$Port,
  [string[]]$Arguments = @(),
  [hashtable]$Env = @{},
  [string]$EnvFile,
  [string]$ReadyPattern = 'Now listening on',
  [int]$TimeoutSeconds = 120,
  [string]$StateDir = (Join-Path ([IO.Path]::GetTempPath()) 'before-after-proof-hosts'),
  [switch]$Stop
)
$ErrorActionPreference = 'Stop'
$stateFile = Join-Path $StateDir "$Name-pids.json"

function Get-CommandLine([int]$ProcessId) {
  $p = Get-CimInstance Win32_Process -Filter "ProcessId=$ProcessId" -ErrorAction SilentlyContinue
  if ($p) { $p.CommandLine } else { $null }
}

if ($Stop) {
  if (-not (Test-Path $stateFile)) { Write-Output "no state file $stateFile; nothing to stop"; exit 0 }
  $state = Get-Content $stateFile -Raw | ConvertFrom-Json
  $failed = $false
  foreach ($p in @($state.processes)) {
    $now = Get-CommandLine $p.pid
    if ($null -eq $now) { Write-Output "pid $($p.pid) already gone"; continue }
    if ($now -ne $p.commandLine) {
      Write-Output "pid $($p.pid) NOT stopped: its command line changed (pid reused?)`n  recorded: $($p.commandLine)`n  now:      $now"
      $failed = $true
      continue
    }
    Stop-Process -Id $p.pid -Force -Confirm:$false
    Write-Output "stopped pid $($p.pid) ($($p.exe))"
  }
  if (-not $failed) { Remove-Item $stateFile -Confirm:$false }
  exit ([int]$failed)
}

if (-not $Source -or -not $Exe -or -not $Port) { throw 'Start needs -Source, -Exe and -Port (or -Stop).' }
if (Test-Path $stateFile) { throw "$stateFile exists: host '$Name' may still run. Stop it first with -Name $Name -Stop." }
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) { throw "port $Port is already in use" }

$Source = (Resolve-Path $Source).Path
$exePath = if ([IO.Path]::IsPathRooted($Exe)) { $Exe } elseif (Test-Path (Join-Path $Source $Exe)) { Join-Path $Source $Exe } else { $Exe }
$file, $argList = if ($exePath -like '*.dll') { 'dotnet', (@("`"$exePath`"") + $Arguments) } else { $exePath, $Arguments }

$vars = @{ ASPNETCORE_URLS = "http://localhost:$Port" }
if ($EnvFile) { (Get-Content $EnvFile -Raw | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $vars[$_.Name] = [string]$_.Value } }
foreach ($k in $Env.Keys) { $vars[$k] = [string]$Env[$k] }

New-Item -ItemType Directory -Force $StateDir | Out-Null
$log = Join-Path $StateDir "$Name.out.log"
$err = Join-Path $StateDir "$Name.err.log"
Remove-Item $log, $err -Force -Confirm:$false -ErrorAction SilentlyContinue
$saved = @{}
foreach ($k in $vars.Keys) { $saved[$k] = [Environment]::GetEnvironmentVariable($k); [Environment]::SetEnvironmentVariable($k, $vars[$k]) }
try {
  # Started through the shell so the host does not inherit the caller's output pipe (a caller reading it would never return).
  $psi = [Diagnostics.ProcessStartInfo]::new('cmd.exe')
  $psi.Arguments = "/d /s /c `"`"$file`" $($argList -join ' ') > `"$log`" 2> `"$err`"`""
  $psi.WorkingDirectory = $Source
  $psi.UseShellExecute = $true
  $psi.WindowStyle = 'Hidden'
  $proc = [Diagnostics.Process]::Start($psi)
} finally {
  foreach ($k in $saved.Keys) { [Environment]::SetEnvironmentVariable($k, $saved[$k]) }
}

$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
$ready = $false
while ((Get-Date) -lt $deadline) {
  if ($proc.HasExited) { break }
  $text = (Get-Content $log -Raw -ErrorAction SilentlyContinue) + (Get-Content $err -Raw -ErrorAction SilentlyContinue)
  if ($text -and $text -match $ReadyPattern) { $ready = $true; break }
  Start-Sleep -Milliseconds 300
}
if (-not $ready) {
  $tail = (Get-Content $log, $err -Tail 15 -ErrorAction SilentlyContinue) -join "`n"
  if (-not $proc.HasExited -and (Get-CommandLine $proc.Id)) {
    Get-CimInstance Win32_Process -Filter "ParentProcessId=$($proc.Id)" -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -Confirm:$false }
    Stop-Process -Id $proc.Id -Force -Confirm:$false -ErrorAction SilentlyContinue
  }
  throw "host '$Name' did not become ready (pattern '$ReadyPattern', exited: $($proc.HasExited)). Last output:`n$tail"
}

$procs = @([pscustomobject]@{ pid = $proc.Id; exe = $file; commandLine = (Get-CommandLine $proc.Id) })
Get-CimInstance Win32_Process -Filter "ParentProcessId=$($proc.Id)" -ErrorAction SilentlyContinue | ForEach-Object {
  $procs += [pscustomobject]@{ pid = $_.ProcessId; exe = $_.ExecutablePath; commandLine = $_.CommandLine }
}
[pscustomobject]@{
  name = $Name; port = $Port; url = "http://localhost:$Port"; source = $Source; started = (Get-Date).ToString('s')
  envKeys = @($vars.Keys | Sort-Object); out = $log; err = $err; processes = $procs
} | ConvertTo-Json -Depth 4 | Set-Content $stateFile -Encoding utf8
Write-Output "host '$Name' ready on http://localhost:$Port (pid $($proc.Id)); state $stateFile"
