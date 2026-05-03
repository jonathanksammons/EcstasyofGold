import logging
import os
import time
from collections import defaultdict, deque
from collections.abc import Callable

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware

from app.ai.insights import generate_insights
from app.ai.location_prior import apply_location_prior
from app.analysis.gold_overlay import fetch_gold_overlay
from app.analysis.metrics import aggregate_metrics
from app.models import AnalyzeLocationResponse, GoldOverlayRequest, LocationRequest
from app.simulation.engine import run_simulation

load_dotenv()

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="AI Geospatial Analysis API",
    version="0.1.0",
    description="Backend API for a Chrome extension overlay on Google Maps.",
)


def _csv_env(name: str, default: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


allowed_origins = _csv_env(
    "CORS_ALLOWED_ORIGINS",
    "http://localhost:8000,http://127.0.0.1:8000,https://www.google.com,https://maps.google.com",
)
allowed_origin_regex = os.getenv(
    "CORS_ALLOWED_ORIGIN_REGEX",
    r"^chrome-extension://[a-z]{32}$",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_origin_regex=allowed_origin_regex,
    allow_credentials=False,
    allow_methods=["POST", "OPTIONS"],
    allow_headers=["content-type"],
)

RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))
RATE_LIMIT_MAX_REQUESTS = int(os.getenv("RATE_LIMIT_MAX_REQUESTS", "60"))
_rate_limit_store: defaultdict[str, deque[float]] = defaultdict(deque)


def _enforce_rate_limit(client_id: str, now: Callable[[], float] = time.time) -> None:
    """In-memory placeholder; replace with Redis or API gateway limits in production."""
    current_time = now()
    request_times = _rate_limit_store[client_id]
    while request_times and current_time - request_times[0] > RATE_LIMIT_WINDOW_SECONDS:
        request_times.popleft()

    if len(request_times) >= RATE_LIMIT_MAX_REQUESTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please retry shortly.",
        )

    request_times.append(current_time)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/analyze-location", response_model=AnalyzeLocationResponse)
async def analyze_location(payload: LocationRequest, request: Request) -> dict:
    client_id = request.client.host if request.client else "unknown"
    _enforce_rate_limit(client_id)

    try:
        logger.info("Analyzing location lat=%s lng=%s", payload.lat, payload.lng)
        simulation = run_simulation(payload.lat, payload.lng)
        simulation = apply_location_prior(payload.lat, payload.lng, simulation)
        metrics = aggregate_metrics(simulation)
        insights = generate_insights(
            {
                "location": {"lat": payload.lat, "lng": payload.lng},
                "simulation": simulation,
                "metrics": metrics,
            }
        )
        return {
            "metrics": metrics,
            "evidence": {
                "signals": {
                    "gold_probability": simulation["gold_probability"],
                    "iron_signal": simulation["iron_signal"],
                    "terrain_variation": simulation["terrain_variation"],
                },
                "data_mode": simulation.get("data_mode", "unknown"),
                "data_sources": simulation.get("data_sources", []),
                "feature_notes": simulation.get("feature_notes", {}),
            },
            "insights": insights,
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Location analysis failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Location analysis failed",
        ) from exc


@app.post("/gold-district-overlay")
async def gold_district_overlay(payload: GoldOverlayRequest, request: Request) -> dict:
    client_id = request.client.host if request.client else "unknown"
    _enforce_rate_limit(client_id)

    if payload.north <= payload.south:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="north must be greater than south",
        )

    try:
        return fetch_gold_overlay(
            {
                "north": payload.north,
                "south": payload.south,
                "east": payload.east,
                "west": payload.west,
            },
            payload.zoom,
        )
    except Exception as exc:
        logger.exception("Gold district overlay failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Gold district overlay failed",
        ) from exc
