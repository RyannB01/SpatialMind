<# Present the source room in SpatialMind, then run its existing earthquake rescue. #>
param([string]$Folder = '', [switch]$SkipWebsite)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
if (-not $Folder) {
    $Folder = Join-Path $projectRoot 'exports\missions\hostel-presentation\earthquake'
    if (-not (Test-Path -LiteralPath (Join-Path $Folder 'mission.json'))) {
        if (-not (Test-Path -LiteralPath (Join-Path $projectRoot 'exports\missions\hostel-enhanced\earthquake\mission.json'))) {
            throw 'No prepared local mission is installed. Build a mission from your room using scripts/new-gazebo-mission.ps1, then pass -MissionFolder to RUN_EARTHQUAKE_DEMO.ps1.'
        }
        $python = Join-Path $projectRoot 'backend\.venv\Scripts\python.exe'
        & $python (Join-Path $PSScriptRoot 'prepare-earthquake-demo.py')
        if ($LASTEXITCODE -ne 0) { throw 'Could not prepare the farther rescue target.' }
    }
}
$Folder = (Resolve-Path -LiteralPath $Folder).Path
$mission = Get-Content -LiteralPath (Join-Path $Folder 'mission.json') -Raw | ConvertFrom-Json
if ($mission.hazard -ne 'earthquake') { throw 'Choose an earthquake mission folder.' }
$modelId = Split-Path -Leaf $mission.source.TrimEnd('\','/')
$modelFile = Join-Path $projectRoot "backend\models\$modelId\model.glb"
if (-not (Test-Path -LiteralPath $modelFile)) {
    throw "The source model $modelId is missing from this installation. Open the source export's model in SpatialMind before presenting this mission."
}

function Test-DemoUrl([string]$Url) {
    try {
        $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 5
        return $response.StatusCode -eq 200
    } catch { return $false }
}

Write-Host "Source SpatialMind model: $modelId"
Write-Host "Gazebo mission: $Folder"
$factor = $mission.resizing.horizontal_factor
if ($factor -and $factor -ne 1) {
    Write-Host "Existing mission uses $factor x room width/length; height and furniture sizes are preserved."
}
if (-not $SkipWebsite) {
    $url = "http://localhost:3000/lab/$modelId"
    if (-not (Test-DemoUrl 'http://127.0.0.1:8000/health') -or -not (Test-DemoUrl $url)) {
        $portableLauncher = Join-Path $projectRoot 'START.ps1'
        if (Test-Path -LiteralPath $portableLauncher) { & $portableLauncher }
        else { & (Join-Path $PSScriptRoot 'start-local.ps1') }
        $deadline = (Get-Date).AddSeconds(120)
        while (-not (Test-DemoUrl $url)) {
            if ((Get-Date) -gt $deadline) { throw 'Website did not become ready. Check the SpatialMind startup output.' }
            Start-Sleep -Seconds 2
        }
    }
    Start-Process $url
    Write-Host ''
    Write-Host '1. Show the room in SpatialMind: rotate, switch views, inspect material labels.'
    Write-Host '2. Explain that Gazebo uses this source room and its computed earthquake aftermath.'
    Write-Host '3. Close any previous Gazebo window before continuing.'
    $null = Read-Host 'Press Enter when you are ready to show the robot'
}
Write-Host ''
Write-Host 'Opening the earthquake aftermath. The robot will collect the marked package and return it to base.'
Write-Host 'This starts rescue directly; there is no preliminary patrol or disaster animation to wait through.'
Write-Host 'Keep this terminal open. Gazebo stays open after the mission finishes.'
& (Join-Path $PSScriptRoot 'start-gazebo-mission.ps1') -Folder $Folder -Mode rescue
if ($LASTEXITCODE -ne 0) { throw "Rescue demonstration failed; inspect $Folder\mission-result.json and gazebo.log." }
