<# Build a reusable Gazebo-only mission from a saved model or full SpatialMind export. #>
param(
    [Parameter(Mandatory=$true)][string]$Source,
    [Parameter(Mandatory=$true)][ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$')][string]$Name,
    [ValidateSet('earthquake','fire','flood','all')][string]$Hazard='all',
    [ValidateSet('mild','moderate','strong')][string]$Severity='strong',
    [double]$HorizontalFactor=1,
    [switch]$Run
)
$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
$python=Join-Path $projectRoot 'backend\.venv\Scripts\python.exe'
$sourcePath=(Resolve-Path -LiteralPath $Source).Path
if ($Hazard -eq 'all') {
    $suiteOutput=Join-Path $projectRoot "exports\missions\$Name"
    & $python (Join-Path $PSScriptRoot 'build-gazebo-suite.py') --source $sourcePath --output $suiteOutput --severity $Severity --horizontal-factor $HorizontalFactor
    if ($LASTEXITCODE -ne 0) { throw 'One or more suite builds failed; inspect suite.json for each hazard.' }
    if ($Run) { & (Join-Path $PSScriptRoot 'start-gazebo-suite.ps1') -Folder $suiteOutput }
    exit $LASTEXITCODE
}
$output=Join-Path $projectRoot "exports\missions\$Name\$Hazard"
if (Test-Path -LiteralPath (Join-Path $output 'mission.json')) { throw "A mission already exists at $output. Run it with start-gazebo-mission.ps1 -Folder '$output', or use a new Name to rebuild." }
& $python (Join-Path $PSScriptRoot 'build-gazebo-mission.py') --source $sourcePath --output $output --hazard $Hazard --horizontal-factor $HorizontalFactor --severity $Severity
if ($LASTEXITCODE -ne 0) { throw 'Mission build failed; inspect build-status.json in the output folder.' }
Write-Host "Ready: $output"
if ($Run) { & (Join-Path $PSScriptRoot 'start-gazebo-mission.ps1') -Folder $output }
