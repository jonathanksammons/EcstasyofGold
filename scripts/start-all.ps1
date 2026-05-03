param(
    [int]$Port = 8000,
    [string]$HostName = "0.0.0.0",
    [switch]$SkipInstall
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$BackendDir = Join-Path $RepoRoot "backend"
$VenvDir = Join-Path $BackendDir ".venv"
$Python = Join-Path $VenvDir "Scripts\python.exe"
$EnvFile = Join-Path $BackendDir ".env"
$EnvExample = Join-Path $BackendDir ".env.example"
$PidFile = Join-Path $BackendDir ".backend.pid"
$LogFile = Join-Path $BackendDir "backend.log"
$ErrLogFile = Join-Path $BackendDir "backend.err.log"

function Ensure-EnvFile {
    if (-not (Test-Path -LiteralPath $EnvFile)) {
        Copy-Item -LiteralPath $EnvExample -Destination $EnvFile
        Write-Output "Created backend\.env from backend\.env.example"
    }

    $content = Get-Content -Raw -LiteralPath $EnvFile
    $prefix = ""
    if ($content -notmatch "(?m)^USE_MOCK_LLM=") {
        $prefix += "USE_MOCK_LLM=true`r`n"
    }
    if ($content -notmatch "(?m)^USGS_API_TIMEOUT_SECONDS=") {
        $prefix += "USGS_API_TIMEOUT_SECONDS=2`r`n"
    }
    if ($content -notmatch "(?m)^USGS_MRDS_SEARCH_DEGREES=") {
        $prefix += "USGS_MRDS_SEARCH_DEGREES=0.15`r`n"
    }
    if ($content -notmatch "(?m)^USGS_TERRAIN_SAMPLE_DEGREES=") {
        $prefix += "USGS_TERRAIN_SAMPLE_DEGREES=0.01`r`n"
    }

    if ($prefix) {
        Set-Content -LiteralPath $EnvFile -Value ($prefix + $content) -NoNewline
        Write-Output "Backfilled missing backend\.env defaults"
    }
}

function Ensure-Venv {
    if (-not (Test-Path -LiteralPath $Python)) {
        Write-Output "Creating backend virtual environment..."
        python -m venv $VenvDir
    }

    if (-not (Test-Path -LiteralPath $Python)) {
        throw "Virtual environment python was not found at $Python"
    }

    if (-not $SkipInstall) {
        Write-Output "Installing backend dependencies..."
        & $Python -m pip install -r (Join-Path $BackendDir "requirements.txt") | Out-Null
    }
}

function Stop-ConflictingBackends {
    $stopScript = Join-Path $PSScriptRoot "stop-all.ps1"
    if (Test-Path -LiteralPath $stopScript) {
        & $stopScript -Port $Port
    }
}

function Start-Backend {
    Write-Output "Starting backend on http://localhost:$Port ..."
    $process = Start-Process `
        -FilePath $Python `
        -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", $HostName, "--port", "$Port") `
        -WorkingDirectory $BackendDir `
        -WindowStyle Hidden `
        -RedirectStandardOutput $LogFile `
        -RedirectStandardError $ErrLogFile `
        -PassThru

    Set-Content -LiteralPath $PidFile -Value $process.Id
    Write-Output "Backend started with pid $($process.Id)"
}

function Wait-ForHealth {
    $healthUrls = @(
        "http://127.0.0.1:$Port/health",
        "http://localhost:$Port/health"
    )
    for ($attempt = 1; $attempt -le 20; $attempt++) {
        foreach ($healthUrl in $healthUrls) {
            try {
                $response = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 2
                if ($response.status -eq "ok") {
                    Write-Output "Health check passed: $healthUrl"
                    return
                }
            }
            catch {
                # Try the next URL or retry after a short wait.
            }
        }
        Start-Sleep -Milliseconds 500
    }

    Write-Output "Backend did not pass health check. Last stderr lines:"
    if (Test-Path -LiteralPath $ErrLogFile) {
        Get-Content -Tail 40 -LiteralPath $ErrLogFile
    }
    throw "Backend failed health check"
}

Ensure-EnvFile
Ensure-Venv
Stop-ConflictingBackends
Start-Backend
Wait-ForHealth

Write-Output "Backend is ready at http://127.0.0.1:$Port"
