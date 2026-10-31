<#
Starts the local SpatialMind services without changing user data.

Run from the project root:
  powershell -ExecutionPolicy Bypass -File .\scripts\start-local.ps1
#>

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$backendRoot = Join-Path $projectRoot "backend"
$frontendRoot = Join-Path $projectRoot "frontend"
$ollamaExecutable = Join-Path $projectRoot 'Ollama\ollama.exe'
$ollamaModels = Join-Path $projectRoot 'models'
if (-not (Test-Path -LiteralPath $ollamaExecutable)) {
    $installedOllama = Get-Command ollama.exe -ErrorAction SilentlyContinue
    $ollamaExecutable = if ($installedOllama) { $installedOllama.Source } else { $null }
}

function Test-LocalPort {
    param([int]$Port)
    # Get-NetTCPConnection can require elevated permissions on some Windows
    # installations. The .NET listener list is available to a normal shell.
    $listeners = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
    return $null -ne ($listeners | Where-Object { $_.Port -eq $Port } | Select-Object -First 1)
}

function Start-SpatialProcess {
    param(
        [string]$FilePath,
        [string[]]$ArgumentList,
        [string]$WorkingDirectory
    )
    # Some Windows environments expose both Path and PATH to PowerShell.
    # Start-Process then fails while cloning its environment before launching
    # anything. cmd /c start avoids that PowerShell-specific failure while
    # /b keeps the helper process out of a separate visible window.
    $quotedArguments = ($ArgumentList | ForEach-Object { '"' + ($_ -replace '"', '""') + '"' }) -join ' '
    $quotedFilePath = '"' + $FilePath + '"'
    if ([IO.Path]::GetExtension($FilePath).ToLowerInvariant() -in @('.cmd', '.bat')) {
        # npm.cmd normally lives below Program Files. Start it through cmd's
        # CALL builtin so its quoted path remains the program, not a title.
        $command = 'start "" /b cmd.exe /d /c call ' + $quotedFilePath + ' ' + $quotedArguments
    }
    else {
        $command = 'start "" /b ' + $quotedFilePath + ' ' + $quotedArguments
    }
    Push-Location $WorkingDirectory
    try {
        & cmd.exe /d /c $command
    }
    finally {
        Pop-Location
    }
}

if (Test-LocalPort -Port 11434) {
    Write-Host "Local AI is already running on port 11434."
}
elseif ($ollamaExecutable) {
    $previousModels = $env:OLLAMA_MODELS
    if (Test-Path -LiteralPath $ollamaModels) { $env:OLLAMA_MODELS = $ollamaModels }
    Start-SpatialProcess -FilePath $ollamaExecutable -ArgumentList @("serve") -WorkingDirectory (Split-Path -Parent $ollamaExecutable)
    if ($null -eq $previousModels) {
        Remove-Item Env:OLLAMA_MODELS -ErrorAction SilentlyContinue
    }
    else {
        $env:OLLAMA_MODELS = $previousModels
    }
    Write-Host 'Started optional local AI. Install the configured model with ollama pull if needed.'
}
else {
    Write-Host 'Ollama is not installed. Continuing with scanning and simulation; local chat will be unavailable.'
}

if (-not (Test-LocalPort -Port 8000)) {
    $pythonExecutable = Join-Path $backendRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $pythonExecutable)) {
        throw 'Create backend/.venv and install backend/requirements-materials.txt first; see README.md.'
    }
    $backendArguments = @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000")
    $environmentFile = Join-Path $backendRoot ".env"
    if (Test-Path -LiteralPath $environmentFile) { $backendArguments += @("--env-file", $environmentFile) }
    Start-SpatialProcess -FilePath $pythonExecutable -ArgumentList $backendArguments -WorkingDirectory $backendRoot
    Write-Host "Started SpatialMind backend on port 8000."
}
else {
    Write-Host "SpatialMind backend is already running on port 8000."
}

if (-not (Test-LocalPort -Port 3000)) {
    $npmExecutable = (Get-Command npm.cmd -ErrorAction Stop).Source
    $buildMarker = Join-Path $frontendRoot ".next\BUILD_ID"
    if (-not (Test-Path $buildMarker)) {
        Write-Host "Building the SpatialMind frontend for stable local serving..."
        Push-Location $frontendRoot
        try {
            & $npmExecutable run build
            if ($LASTEXITCODE -ne 0) {
                throw "Frontend production build failed."
            }
        }
        finally {
            Pop-Location
        }
    }
    $nodeExecutable = (Get-Command node.exe -ErrorAction Stop).Source
    $nextCli = Join-Path $frontendRoot "node_modules\next\dist\bin\next"
    Start-SpatialProcess -FilePath $nodeExecutable -ArgumentList @($nextCli, "start", "-p", "3000") -WorkingDirectory $frontendRoot
    Write-Host "Started stable SpatialMind frontend on port 3000."
}
else {
    Write-Host "SpatialMind frontend is already running on port 3000."
}

Write-Host ""
Write-Host "PC application: http://localhost:3000"
Write-Host "PC 3D library: http://localhost:3000/library"
Write-Host "Phone recording: follow HOW_TO_USE_SPATIALMIND.txt, section 2 (private capture relay on port 3002)."
