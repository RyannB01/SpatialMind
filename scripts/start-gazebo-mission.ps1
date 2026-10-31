<# Opens a Gazebo-only normal patrol, disaster aftermath, or rescue-package mission. #>
param(
    [string]$Folder = '',
    [switch]$Headless,
    [ValidateSet('all','normal','disaster','aftermath','rescue')][string]$Mode='all'
)
$ErrorActionPreference='Stop'
$projectRoot=Split-Path -Parent $PSScriptRoot
if (-not $Folder) { $Folder=Join-Path $projectRoot 'exports\robot-mission' }
$resolvedFolder=(Resolve-Path -LiteralPath $Folder).Path
if (-not (Test-Path -LiteralPath (Join-Path $resolvedFolder 'mission.json'))) { throw 'Build the mission first with scripts/build-gazebo-mission.py.' }
$buildStatusPath=Join-Path $resolvedFolder 'build-status.json'
if (Test-Path -LiteralPath $buildStatusPath) {
    $missionBuild=Get-Content -LiteralPath $buildStatusPath -Raw | ConvertFrom-Json
    if (-not $missionBuild.ready) { throw "The latest mission build is incomplete or failed. Rebuild it before launching: $($missionBuild.error)" }
}
$distribution='Ubuntu-24.04'
$linuxScripts=& wsl.exe -d $distribution --exec wslpath -a -- $PSScriptRoot.Replace('\','/')
if ($LASTEXITCODE -ne 0) { throw 'Could not locate mission scripts in WSL.' }
$linuxFolder=& wsl.exe -d $distribution --exec wslpath -a -- $resolvedFolder.Replace('\','/')
if ($LASTEXITCODE -ne 0) { throw 'Could not locate mission folder in WSL.' }
& wsl.exe -d $distribution -- mountpoint -q /mnt/shared_memory
if ($LASTEXITCODE -ne 0) {
    & wsl.exe -d $distribution -u root -- bash "$($linuxScripts.Trim())/repair-wslg.sh"
    if ($LASTEXITCODE -ne 0) { throw 'WSLg display repair failed.' }
}
$missionArguments=@('-d',$distribution,'--exec','python3',"$($linuxScripts.Trim())/gazebo-mission-session.py",$linuxFolder.Trim())
if ($Headless) { $missionArguments+='--headless' }
$missionArguments+=@('--mode',$Mode)
& wsl.exe @missionArguments
exit $LASTEXITCODE
