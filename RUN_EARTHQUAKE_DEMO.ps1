<# One presentation entry point: website, then live earthquake-aftermath rescue. #>
param([switch]$RobotOnly, [string]$MissionFolder='')
$ErrorActionPreference='Stop'
& (Join-Path $PSScriptRoot 'scripts\demonstrate-earthquake.ps1') -SkipWebsite:$RobotOnly -Folder $MissionFolder
