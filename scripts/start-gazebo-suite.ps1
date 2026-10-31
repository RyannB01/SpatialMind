<# Choose a hazard from a generated all-room suite. Robot remains Gazebo-only. #>
param(
    [string]$Folder='',
    [ValidateSet('earthquake','fire','flood')][string]$Hazard='earthquake',
    [ValidateSet('all','normal','disaster','aftermath','rescue')][string]$Mode='all',
    [switch]$Headless
)
$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
if (-not $Folder) { $Folder=Join-Path $projectRoot 'exports\missions\hostel-enhanced' }
$suite=Get-Content -LiteralPath (Join-Path $Folder 'suite.json') -Raw | ConvertFrom-Json
$mission=$suite.missions.$Hazard
if (-not $mission.ready) { throw "The $Hazard build is not ready: $($mission.error)" }
& (Join-Path $PSScriptRoot 'start-gazebo-mission.ps1') -Folder (Join-Path $Folder $mission.folder) -Mode $Mode -Headless:$Headless
exit $LASTEXITCODE
