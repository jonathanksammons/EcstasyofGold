param(
    [int]$Port = 8000,
    [string]$DockerImage = "geo-ai-backend"
)

$ErrorActionPreference = "Continue"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$BackendDir = Join-Path $RepoRoot "backend"
$PidFile = Join-Path $BackendDir ".backend.pid"

function Stop-ProcessId {
    param([int]$ProcessId, [string]$Reason)

    $process = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    if (-not $process) {
        return $false
    }

    Write-Output "Stopping pid $ProcessId ($($process.ProcessName)) - $Reason"
    Stop-Process -Id $ProcessId -Force -ErrorAction SilentlyContinue
    return $true
}

function Stop-PidFileBackend {
    if (-not (Test-Path -LiteralPath $PidFile)) {
        return
    }

    $rawPid = (Get-Content -Raw -LiteralPath $PidFile).Trim()
    $pidValue = 0
    if ([int]::TryParse($rawPid, [ref]$pidValue)) {
        [void](Stop-ProcessId -ProcessId $pidValue -Reason "backend pid file")
    }

    Remove-Item -LiteralPath $PidFile -Force -ErrorAction SilentlyContinue
}

function Stop-UvicornProcesses {
    try {
        Get-CimInstance Win32_Process |
            Where-Object {
                $_.Name -eq "python.exe" -and
                $_.CommandLine -like "*uvicorn*" -and
                $_.CommandLine -like "*app.main:app*"
            } |
            ForEach-Object {
                [void](Stop-ProcessId -ProcessId ([int]$_.ProcessId) -Reason "uvicorn app.main:app")
            }
    }
    catch {
        Write-Output "Could not inspect python command lines; falling back to port-based shutdown."
    }
}

function Stop-PortPythonProcesses {
    $connections = Get-NetTCPConnection -LocalPort $Port -ErrorAction SilentlyContinue |
        Where-Object { $_.State -eq "Listen" }

    foreach ($connection in $connections) {
        $process = Get-Process -Id $connection.OwningProcess -ErrorAction SilentlyContinue
        if (-not $process) {
            continue
        }

        if ($process.ProcessName -in @("python", "python3", "uvicorn")) {
            [void](Stop-ProcessId -ProcessId $process.Id -Reason "listening on port $Port")
        }
        else {
            Write-Output "Leaving pid $($process.Id) ($($process.ProcessName)) on port $Port alone."
        }
    }
}

function Stop-DockerBackends {
    $docker = Get-Command docker -ErrorAction SilentlyContinue
    if (-not $docker) {
        Write-Output "Docker CLI not found; skipping Docker shutdown."
        return
    }

    try {
        $containerIds = docker ps --filter "ancestor=$DockerImage" --format "{{.ID}}" 2>$null
        foreach ($containerId in $containerIds) {
            if ($containerId) {
                Write-Output "Stopping Docker container $containerId from image $DockerImage"
                docker stop $containerId | Out-Null
            }
        }

        $portContainers = docker ps --format "{{.ID}} {{.Image}} {{.Ports}}" 2>$null |
            Where-Object { $_ -match "0\.0\.0\.0:$Port->$Port/tcp|\[::\]:$Port->$Port/tcp" }

        foreach ($line in $portContainers) {
            $containerId = ($line -split "\s+")[0]
            if ($containerId) {
                Write-Output "Stopping Docker container $containerId publishing port $Port"
                docker stop $containerId | Out-Null
            }
        }
    }
    catch {
        Write-Output "Docker is not available or not running; skipping Docker shutdown."
    }
}

Stop-PidFileBackend
Stop-DockerBackends
Stop-UvicornProcesses
Stop-PortPythonProcesses

$remaining = Get-NetTCPConnection -LocalPort $Port -ErrorAction SilentlyContinue |
    Where-Object { $_.State -eq "Listen" }

if ($remaining) {
    Write-Output "Shutdown finished, but something is still listening on port ${Port}:"
    $remaining | Select-Object LocalAddress, LocalPort, State, OwningProcess | Format-Table | Out-String | Write-Output
}
else {
    Write-Output "All EcstasyofGold backend/Docker processes are stopped."
}
