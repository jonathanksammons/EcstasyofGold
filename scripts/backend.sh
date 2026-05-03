#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
PID_FILE="$BACKEND_DIR/.backend.pid"
LOG_FILE="$BACKEND_DIR/backend.log"
HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8000}"

IS_WSL=false
if [[ -r /proc/version ]] && grep -qiE 'microsoft|wsl' /proc/version; then
  IS_WSL=true
fi

if [[ "$IS_WSL" == "true" ]]; then
  VENV_DIR="$BACKEND_DIR/.venv-wsl"
else
  VENV_DIR="$BACKEND_DIR/.venv"
fi

RUN_WITH_WINDOWS_POWERSHELL=false
if [[ "$IS_WSL" == "true" && -x "$BACKEND_DIR/.venv/Scripts/python.exe" ]] && command -v powershell.exe >/dev/null 2>&1; then
  RUN_WITH_WINDOWS_POWERSHELL=true
fi

if [[ -x "$VENV_DIR/Scripts/python.exe" ]]; then
  PYTHON="$VENV_DIR/Scripts/python.exe"
elif [[ -x "$VENV_DIR/bin/python" ]]; then
  PYTHON="$VENV_DIR/bin/python"
elif [[ "$IS_WSL" != "true" && -x "$BACKEND_DIR/.venv/Scripts/python.exe" ]]; then
  PYTHON="$BACKEND_DIR/.venv/Scripts/python.exe"
elif [[ "$IS_WSL" != "true" && -x "$BACKEND_DIR/.venv/bin/python" ]]; then
  PYTHON="$BACKEND_DIR/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON="python3"
else
  PYTHON="python"
fi

is_running() {
  if [[ ! -f "$PID_FILE" ]]; then
    return 1
  fi

  local pid
  pid="$(cat "$PID_FILE")"
  if kill -0 "$pid" >/dev/null 2>&1; then
    return 0
  fi

  if command -v powershell.exe >/dev/null 2>&1; then
    local count
    count="$(powershell.exe -NoProfile -Command "\$pidToCheck = $pid; (Get-Process -Id \$pidToCheck -ErrorAction SilentlyContinue | Measure-Object).Count" | tr -d '\r')"
    [[ "$count" != "0" ]]
    return
  fi

  return 1
}

ensure_backend_ready() {
  cd "$ROOT_DIR"

  if [[ ! -f "$BACKEND_DIR/.env" && -f "$BACKEND_DIR/.env.example" ]]; then
    cp "$BACKEND_DIR/.env.example" "$BACKEND_DIR/.env"
    echo "Created backend/.env from backend/.env.example"
  fi

  if [[ -f "$BACKEND_DIR/.env" ]] && ! grep -q '^USE_MOCK_LLM=' "$BACKEND_DIR/.env"; then
    local env_tmp
    env_tmp="$(mktemp)"
    {
      echo "USE_MOCK_LLM=true"
      cat "$BACKEND_DIR/.env"
    } >"$env_tmp"
    mv "$env_tmp" "$BACKEND_DIR/.env"
    echo "Added USE_MOCK_LLM=true to backend/.env"
  fi

  local usgs_prefix=""
  grep -q '^USGS_API_TIMEOUT_SECONDS=' "$BACKEND_DIR/.env" || usgs_prefix+="USGS_API_TIMEOUT_SECONDS=2"$'\n'
  grep -q '^USGS_MRDS_SEARCH_DEGREES=' "$BACKEND_DIR/.env" || usgs_prefix+="USGS_MRDS_SEARCH_DEGREES=0.15"$'\n'
  grep -q '^USGS_TERRAIN_SAMPLE_DEGREES=' "$BACKEND_DIR/.env" || usgs_prefix+="USGS_TERRAIN_SAMPLE_DEGREES=0.01"$'\n'

  if [[ -n "$usgs_prefix" ]]; then
    local env_tmp
    env_tmp="$(mktemp)"
    {
      printf "%s" "$usgs_prefix"
      cat "$BACKEND_DIR/.env"
    } >"$env_tmp"
    mv "$env_tmp" "$BACKEND_DIR/.env"
    echo "Added missing USGS feature settings to backend/.env"
  fi

  if [[ "$RUN_WITH_WINDOWS_POWERSHELL" == "true" ]]; then
    local win_backend
    win_backend="$(wslpath -w "$BACKEND_DIR")"
    echo "Installing backend dependencies with Windows Python..."
    powershell.exe -NoProfile -Command "\$backend = '$win_backend'; Set-Location \$backend; & '.\\.venv\\Scripts\\python.exe' -m pip install -r requirements.txt | Out-Null"
    return
  fi

  if [[ ! -d "$VENV_DIR" ]]; then
    echo "Creating backend virtual environment..."
    "$PYTHON" -m venv "$VENV_DIR"
  fi

  if [[ -x "$VENV_DIR/Scripts/python.exe" ]]; then
    PYTHON="$VENV_DIR/Scripts/python.exe"
  else
    PYTHON="$VENV_DIR/bin/python"
  fi

  echo "Installing backend dependencies..."
  "$PYTHON" -m pip install -r "$BACKEND_DIR/requirements.txt" >/dev/null
}

start_backend() {
  if is_running; then
    echo "Backend is already running on http://localhost:$PORT (pid $(cat "$PID_FILE"))."
    return
  fi

  ensure_backend_ready

  if [[ "$RUN_WITH_WINDOWS_POWERSHELL" == "true" ]]; then
    local win_backend
    win_backend="$(wslpath -w "$BACKEND_DIR")"
    echo "Starting backend on http://localhost:$PORT with Windows Python..."
    powershell.exe -NoProfile -Command "\$backend = '$win_backend'; \$python = Join-Path \$backend '.venv\\Scripts\\python.exe'; \$p = Start-Process -FilePath \$python -ArgumentList @('-m','uvicorn','app.main:app','--host','$HOST','--port','$PORT') -WorkingDirectory \$backend -WindowStyle Hidden -PassThru; Write-Output \$p.Id" | tr -d '\r' >"$PID_FILE"
    sleep 1
    echo "Backend started (pid $(cat "$PID_FILE"))."
    return
  fi

  cd "$BACKEND_DIR"

  echo "Starting backend on http://localhost:$PORT..."
  nohup "$PYTHON" -m uvicorn app.main:app --host "$HOST" --port "$PORT" >"$LOG_FILE" 2>&1 &
  echo "$!" >"$PID_FILE"
  sleep 1

  if is_running; then
    echo "Backend started (pid $(cat "$PID_FILE")). Logs: backend/backend.log"
  else
    rm -f "$PID_FILE"
    echo "Backend failed to start. Check backend/backend.log"
    exit 1
  fi
}

stop_by_pid_file() {
  if ! is_running; then
    rm -f "$PID_FILE"
    return 1
  fi

  local pid
  pid="$(cat "$PID_FILE")"
  echo "Stopping backend pid $pid..."
  kill "$pid" >/dev/null 2>&1 || true
  if command -v powershell.exe >/dev/null 2>&1; then
    powershell.exe -NoProfile -Command "\$pidToStop = $pid; Stop-Process -Id \$pidToStop -Force -ErrorAction SilentlyContinue" >/dev/null 2>&1 || true
  fi
  sleep 1

  if kill -0 "$pid" >/dev/null 2>&1; then
    kill -9 "$pid" >/dev/null 2>&1 || true
  fi

  rm -f "$PID_FILE"
  return 0
}

stop_untracked_uvicorn() {
  local stopped=1

  if command -v pgrep >/dev/null 2>&1 && command -v pkill >/dev/null 2>&1; then
    if pgrep -f "uvicorn app.main:app" >/dev/null 2>&1; then
      echo "Stopping uvicorn backend process..."
      pkill -f "uvicorn app.main:app" || true
      stopped=0
    fi
  fi

  if [[ "$stopped" != "0" ]] && command -v powershell.exe >/dev/null 2>&1; then
    powershell.exe -NoProfile -Command \
      'Get-CimInstance Win32_Process | Where-Object { $_.Name -eq "python.exe" -and $_.CommandLine -like "*uvicorn*app.main:app*" } | ForEach-Object { $targetPid = $_.ProcessId; Stop-Process -Id $targetPid -Force -ErrorAction SilentlyContinue; Write-Output ("Stopped pid " + $targetPid) }' \
      || true
    stopped=0
  fi

  return "$stopped"
}

stop_backend() {
  if command -v powershell.exe >/dev/null 2>&1; then
    local win_script
    win_script="$(wslpath -w "$ROOT_DIR/scripts/stop-all.ps1" 2>/dev/null || printf '%s' "$ROOT_DIR/scripts/stop-all.ps1")"
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$win_script" | tr -d '\r'
    return
  fi

  if stop_by_pid_file; then
    echo "Backend stopped."
    return
  fi

  if stop_untracked_uvicorn; then
    echo "Backend stopped."
    return
  fi

  echo "Backend is not running."
}

status_backend() {
  if is_running; then
    echo "Backend is running on http://localhost:$PORT (pid $(cat "$PID_FILE"))."
    return
  fi

  if command -v pgrep >/dev/null 2>&1 && pgrep -f "uvicorn app.main:app" >/dev/null 2>&1; then
    echo "Backend is running, but it was not started by this script."
    return
  fi

  if command -v powershell.exe >/dev/null 2>&1; then
    local count
    count="$(powershell.exe -NoProfile -Command '(Get-CimInstance Win32_Process | Where-Object { $_.Name -eq "python.exe" -and $_.CommandLine -like "*uvicorn*app.main:app*" } | Measure-Object).Count' | tr -d '\r')"
    if [[ "$count" != "0" ]]; then
      echo "Backend is running, but it was not started by this script."
      return
    fi
  fi

  echo "Backend is not running."
}

case "${1:-status}" in
  on|start)
    start_backend
    ;;
  off|stop)
    stop_backend
    ;;
  restart)
    stop_backend
    start_backend
    ;;
  status)
    status_backend
    ;;
  logs)
    tail -n 80 "$LOG_FILE"
    ;;
  *)
    echo "Usage: $0 {on|off|restart|status|logs}"
    exit 2
    ;;
esac
