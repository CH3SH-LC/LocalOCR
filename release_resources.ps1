# Release LocalOCR GPU/API resources before starting other heavy local workloads.
param(
    [int]$Port = 18665,
    [int]$WslTimeoutSec = 10,
    [switch]$IdleGpuOnly
)

$ErrorActionPreference = 'Stop'
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

try {
    $stop = Join-Path $ScriptDir "stop_server.ps1"
    if ($IdleGpuOnly -and -not (Get-Command -Name $stop -CommandType ExternalScript).Parameters.ContainsKey('IdleGpuOnly')) {
        throw "Idle GPU release requires the matching stop script."
    }
    $options = if ($IdleGpuOnly) { @{IdleGpuOnly=$true} } else { @{} }
    & $stop -Port $Port -WslTimeoutSec $WslTimeoutSec @options
} catch {
    throw "[LocalOCR] Resource release failed; resources were not confirmed released: $($_.Exception.Message)"
}
if ($IdleGpuOnly) { Write-Host "[LocalOCR] No retained GPU workers."; return }
Write-Host "[LocalOCR] LocalOCR resources released." -ForegroundColor Green
