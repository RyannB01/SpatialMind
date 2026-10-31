<#
Opens Gazebo Jetty in Ubuntu-24.04 through WSLg.
Example: .\scripts\start-gazebo.ps1
Example: .\scripts\start-gazebo.ps1 -World 'D:\exports\room\world.sdf'
#>
param(
    [string]$World = 'shapes.sdf',
    [ValidateSet('ogre', 'ogre2')]
    [string]$RenderEngine = 'ogre',
    [ValidateSet('dart', 'bullet')]
    [string]$PhysicsEngine = 'dart',
    [switch]$SoftwareRendering
)

$ErrorActionPreference = 'Stop'
$distribution = 'Ubuntu-24.04'
$linuxScriptDirectory = & wsl.exe -d $distribution --exec wslpath -a -- $PSScriptRoot.Replace('\', '/')
if ($LASTEXITCODE -ne 0) { throw 'Could not locate the Gazebo launch scripts in WSL.' }
$linuxScriptDirectory = $linuxScriptDirectory.Trim()
& wsl.exe -d $distribution -- mountpoint -q /mnt/shared_memory
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Restoring the WSLg shared-memory display connection...'
    & wsl.exe -d $distribution -u root -- bash "$linuxScriptDirectory/repair-wslg.sh"
    if ($LASTEXITCODE -ne 0) { throw 'Could not restore the WSLg display connection.' }
}
$worldArgument = $World
if (Test-Path -LiteralPath $World -PathType Leaf) {
    $resolvedWorld = (Resolve-Path -LiteralPath $World).Path
    $worldArgument = & wsl.exe -d $distribution --exec wslpath -a -- $resolvedWorld.Replace('\', '/')
    if ($LASTEXITCODE -ne 0) { throw 'Could not translate the world path for WSL.' }
    $worldArgument = $worldArgument.Trim()
}

$launchArguments = @('-d', $distribution, '--cd', '~', '--', 'env')
if ($SoftwareRendering) { $launchArguments += 'LIBGL_ALWAYS_SOFTWARE=1' }
$launchArguments += @('bash', "$linuxScriptDirectory/run-gazebo-wsl.sh", '-v', '3', '--render-engine', $RenderEngine, $worldArgument)
if ($PhysicsEngine -eq 'bullet') {
    $launchArguments += @('--physics-engine', 'gz-physics-bullet-featherstone-plugin')
}
& wsl.exe @launchArguments
$gazeboExitCode = $LASTEXITCODE
if ($gazeboExitCode -eq 73) {
    Write-Host 'Gazebo is already open. Select its window in the taskbar; close it before opening another world.'
    exit 0
}
exit $gazeboExitCode
