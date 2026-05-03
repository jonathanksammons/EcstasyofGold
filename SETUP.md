# Setup and Runbook

This file contains the commands for running the AI Geospatial Analysis Platform locally.

For system behavior, architecture, result interpretation, and security notes, see [readme.md](readme.md).

## Recommended Local Workflow

From the repo root:

```powershell
.\scripts\start-all.ps1
.\scripts\stop-all.ps1
```

The PowerShell scripts are the recommended Windows workflow.

Git Bash / WSL compatibility commands:

```bash
bash scripts/backend.sh on
bash scripts/backend.sh status
bash scripts/backend.sh off
```

Other helper commands:

```bash
bash scripts/backend.sh restart
bash scripts/backend.sh logs
```

The helper script:

- creates `backend/.venv` if needed
- installs backend dependencies
- creates `backend/.env` from `backend/.env.example` if missing
- backfills `USE_MOCK_LLM=true` into older local `.env` files
- starts uvicorn in the background
- writes logs to `backend/backend.log`

The `start-all.ps1` script also stops conflicting local backend/Docker processes before starting a fresh backend.

## One-Time Manual Backend Setup

You only need this if you are not using the helper script.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Do not repeatedly copy `.env.example` over `.env`. The `.env` file is your local configuration and may contain local settings or secrets.

## Environment Variables

Default local development:

```text
USE_MOCK_LLM=true
OPENAI_API_KEY=your-openai-api-key
OPENAI_MODEL=gpt-4o-mini
LOG_LEVEL=INFO
USGS_API_TIMEOUT_SECONDS=2
USGS_MRDS_SEARCH_DEGREES=0.15
USGS_TERRAIN_SAMPLE_DEGREES=0.01
```

`USE_MOCK_LLM=true` makes no OpenAI API calls and no external USGS feature calls.

To use real OpenAI calls, real USGS feature lookups, and optional OpenAI location priors when local evidence is sparse:

```text
USE_MOCK_LLM=false
OPENAI_API_KEY=your-real-openai-api-key
```

If `USE_MOCK_LLM=false` but the key is missing, placeholder, invalid, or the API call fails, the backend falls back to deterministic mock insights. If a public USGS service is slow or unavailable, the backend falls back to mock data for that feature. If OpenAI contributes a location prior, it appears under `evidence.feature_notes.ai_location_prior`.

## Run Backend Manually

From `backend/` with the virtual environment activated:

```powershell
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Health check:

```powershell
Invoke-RestMethod http://localhost:8000/health
```

Expected response:

```json
{"status":"ok"}
```

## Load Chrome Extension

1. Open Chrome.
2. Go to `chrome://extensions`.
3. Enable Developer mode.
4. Click Load unpacked.
5. Select the `extension/` directory.
6. Start the backend on `http://localhost:8000`.
7. Open `https://www.google.com/maps`.
8. Select a location or move the map until the URL contains coordinates.
9. Click the map and read the top-right `AI Geospatial` panel.

If you edit extension files, reload the extension in `chrome://extensions` and refresh the Google Maps tab.

## Smoke Test API

```powershell
Invoke-RestMethod `
  -Method Post `
  -Uri http://localhost:8000/analyze-location `
  -ContentType 'application/json' `
  -Body '{"lat":37.7749,"lng":-122.4194}' | ConvertTo-Json -Depth 5
```

Smoke test the bundled gold overlay endpoint:

```powershell
Invoke-RestMethod `
  -Method Post `
  -Uri http://localhost:8000/gold-district-overlay `
  -ContentType 'application/json' `
  -Body '{"north":38.1,"south":37.5,"east":-121.9,"west":-122.8,"zoom":10}' |
  ConvertTo-Json -Depth 6
```

Expected behavior:

- `200` for valid numeric coordinates.
- `422` for invalid, non-numeric, out-of-range, or extra fields.
- `429` when the rate-limit placeholder is exceeded.

## Stop Backend

Recommended full shutdown from PowerShell:

```powershell
.\scripts\stop-all.ps1
```

This stops:

- backend processes started by the helper script
- uvicorn `app.main:app` processes
- Python processes listening on port `8000`
- Docker containers created from the `geo-ai-backend` image
- Docker containers publishing `8000:8000`

If started with the helper script:

```bash
bash scripts/backend.sh off
```

If running in the foreground terminal:

```text
Ctrl+C
```

If a uvicorn backend is stuck in the background on Windows PowerShell:

```powershell
Get-CimInstance Win32_Process |
  Where-Object { $_.Name -eq "python.exe" -and $_.CommandLine -like "*uvicorn*app.main:app*" } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
```

## Docker

Docker is optional for local development. The Python virtual environment is enough.

Build:

```powershell
cd backend
docker build -t geo-ai-backend .
```

Run:

```powershell
docker run --env-file .env -p 8000:8000 geo-ai-backend
```

If Docker returns a pipe error such as `dockerDesktopLinuxEngine`, Docker Desktop is not running or the Linux engine is unavailable. Open Docker Desktop and wait for it to finish starting, or use the non-Docker local backend commands.

## Common Issues

### `Connection refused`

The backend is not running on port `8000`, or another process is blocking the port.

Check:

```bash
bash scripts/backend.sh status
```

### Missing `USE_MOCK_LLM`

Older local `.env` files may not contain the mock setting. Add:

```text
USE_MOCK_LLM=true
```

The helper script also backfills this automatically.

### Still Seeing Real API Errors

Check:

```text
USE_MOCK_LLM=true
```

When mock mode is true, the backend should log:

```text
Using mock LLM response
```

It should also log:

```text
Using mock geospatial feature signals
```

### `422 Unprocessable Entity`

The request body is invalid. `lat` and `lng` must be actual numbers and must be in valid ranges:

- latitude: `-90` to `90`
- longitude: `-180` to `180`

### `Could not detect coordinates`

Google Maps has not exposed coordinates in the URL or visible DOM. Select a place, pan, or zoom until the URL changes, then click again.

### Gold Overlay Does Not Appear

The overlay only draws when the visible map area intersects one of the bundled approximate gold-producing district highlights. Try a known region such as the California Mother Lode, Grass Valley, Cripple Creek, Lead-Deadwood, or the Carlin Trend.

### Extension Does Not Update

Reload the extension in `chrome://extensions`, then refresh the Google Maps tab.

### VS Code `.env` Warning

If VS Code says terminal environment injection is disabled, enable:

```json
{
  "python.terminal.useEnvFile": true,
  "python.envFile": "${workspaceFolder}/backend/.env"
}
```

Then open a new terminal.
