import hashlib
import logging
import math
import os
import random

import httpx

logger = logging.getLogger(__name__)

USGS_EPQS_URL = "https://epqs.nationalmap.gov/v1/json"
USGS_MRDS_BBOX_URL = "https://mrdata.usgs.gov/mrds/search-bbox.php"
USGS_GEOLOGIC_UNIT_URL = "https://mrdata.usgs.gov/geology/state/point-unit.php"


def _clamp(value: float, minimum: float = 0.0, maximum: float = 1.0) -> float:
    return max(minimum, min(maximum, value))


def _env_bool(name: str, default: bool) -> bool:
    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    return raw_value.strip().lower() in {"1", "true", "yes", "on"}


def _seed_for_location(lat: float, lng: float) -> int:
    normalized = f"{lat:.6f}:{lng:.6f}".encode("utf-8")
    digest = hashlib.sha256(normalized).hexdigest()
    return int(digest[:16], 16)


def _mock_features(lat: float, lng: float) -> dict:
    rng = random.Random(_seed_for_location(lat, lng))

    latitude_band = abs(math.sin(math.radians(lat * 1.7)))
    longitude_band = abs(math.cos(math.radians(lng * 0.9)))
    structural_noise = rng.uniform(-0.08, 0.08)

    gold_probability = _clamp(
        0.18 + (0.38 * latitude_band) + (0.26 * rng.random()) + structural_noise
    )
    iron_signal = _clamp(
        0.12 + (0.42 * longitude_band) + (0.28 * rng.random()) - (0.05 * latitude_band)
    )
    terrain_variation = _clamp(
        0.10
        + (0.30 * abs(math.sin(math.radians(lat + lng))))
        + (0.34 * rng.random())
        + (0.08 * abs(lat) / 90)
    )

    return {
        "gold_probability": round(gold_probability, 3),
        "iron_signal": round(iron_signal, 3),
        "terrain_variation": round(terrain_variation, 3),
        "data_mode": "mock",
        "data_sources": ["deterministic coordinate-based mock features"],
        "feature_notes": {
            "gold_probability": "Mock placeholder for future gold evidence layers.",
            "iron_signal": "Mock placeholder for future iron/geophysical evidence layers.",
            "terrain_variation": "Mock placeholder for future elevation-derived terrain relief.",
        },
    }


def _as_float(value: object) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _find_elevation_value(payload: object) -> float | None:
    if isinstance(payload, dict):
        for key in ("value", "Elevation", "elevation"):
            parsed = _as_float(payload.get(key))
            if parsed is not None:
                return parsed
        for value in payload.values():
            found = _find_elevation_value(value)
            if found is not None:
                return found
    elif isinstance(payload, list):
        for item in payload:
            found = _find_elevation_value(item)
            if found is not None:
                return found
    return None


def _fetch_elevation(client: httpx.Client, lat: float, lng: float) -> float | None:
    response = client.get(
        USGS_EPQS_URL,
        params={"x": lng, "y": lat, "units": "Meters", "wkid": 4326},
    )
    response.raise_for_status()
    return _find_elevation_value(response.json())


def _terrain_from_usgs(client: httpx.Client, lat: float, lng: float) -> tuple[float, dict] | None:
    offset = float(os.getenv("USGS_TERRAIN_SAMPLE_DEGREES", "0.01"))
    points = [
        (lat, lng),
        (lat + offset, lng),
        (lat, lng + offset),
    ]
    elevations = [
        elevation
        for point_lat, point_lng in points
        if (elevation := _fetch_elevation(client, point_lat, point_lng)) is not None
    ]

    if len(elevations) < 3:
        return None

    relief_meters = max(elevations) - min(elevations)
    terrain_variation = _clamp(relief_meters / 250.0)
    return round(terrain_variation, 3), {
        "elevation_samples": len(elevations),
        "elevation_min_m": round(min(elevations), 1),
        "elevation_max_m": round(max(elevations), 1),
        "local_relief_m": round(relief_meters, 1),
    }


def _text_contains_any(value: object, terms: tuple[str, ...]) -> bool:
    text = f" {value} ".lower()
    return any(term in text for term in terms)


def _mrds_from_usgs(client: httpx.Client, lat: float, lng: float) -> dict | None:
    radius = float(os.getenv("USGS_MRDS_SEARCH_DEGREES", "0.15"))
    response = client.get(
        USGS_MRDS_BBOX_URL,
        params={
            "xmin": lng - radius,
            "ymin": lat - radius,
            "xmax": lng + radius,
            "ymax": lat + radius,
            "f": "JSON",
        },
    )
    response.raise_for_status()
    payload = response.json()
    features = payload.get("features", []) if isinstance(payload, dict) else []
    if not isinstance(features, list):
        return None

    gold_terms = (" gold ", " au ", "gold,", "gold;", "gold.")
    iron_terms = (" iron ", " fe ", "hematite", "magnetite", "pyrite")
    gold_records = 0
    iron_records = 0
    record_labels: list[str] = []

    for feature in features[:100]:
        properties = feature.get("properties", {}) if isinstance(feature, dict) else {}
        text = " ".join(str(value) for value in properties.values())
        if _text_contains_any(text, gold_terms):
            gold_records += 1
        if _text_contains_any(text, iron_terms):
            iron_records += 1
        label = properties.get("site_name") or properties.get("name") or properties.get("dep_name")
        if label and len(record_labels) < 5:
            record_labels.append(str(label))

    total_records = len(features)
    gold_probability = _clamp(0.08 + (0.09 * min(gold_records, 8)) + (0.01 * min(total_records, 20)))
    iron_signal = _clamp(0.10 + (0.08 * min(iron_records, 8)) + (0.006 * min(total_records, 20)))

    return {
        "gold_probability": round(gold_probability, 3),
        "iron_signal": round(iron_signal, 3),
        "total_mrds_records": total_records,
        "gold_mrds_records": gold_records,
        "iron_mrds_records": iron_records,
        "nearby_record_labels": record_labels,
        "search_radius_degrees": radius,
    }


def _geologic_unit_from_usgs(client: httpx.Client, lat: float, lng: float) -> str | None:
    response = client.get(
        USGS_GEOLOGIC_UNIT_URL,
        params={"x": lng, "y": lat, "q": "b"},
    )
    response.raise_for_status()
    text = response.text.strip()
    return text[:300] if text else None


def _real_features(lat: float, lng: float) -> dict:
    features = _mock_features(lat, lng)
    features["data_mode"] = "real_with_fallback"
    features["data_sources"] = []
    features["feature_notes"] = {}

    timeout_seconds = float(os.getenv("USGS_API_TIMEOUT_SECONDS", "2"))
    try:
        with httpx.Client(timeout=timeout_seconds, headers={"User-Agent": "EcstasyOfGold/0.1"}) as client:
            try:
                mrds = _mrds_from_usgs(client, lat, lng)
                if mrds:
                    features["gold_probability"] = mrds["gold_probability"]
                    features["iron_signal"] = mrds["iron_signal"]
                    features["data_sources"].append("USGS MRData MRDS records")
                    features["feature_notes"]["mineral_records"] = mrds
            except Exception as exc:
                logger.warning("USGS MRDS feature lookup failed; using mock mineral signals: %s", exc)
                features["feature_notes"]["mineral_records"] = "USGS MRDS unavailable; used mock mineral signals."

            try:
                terrain = _terrain_from_usgs(client, lat, lng)
                if terrain:
                    terrain_variation, terrain_notes = terrain
                    features["terrain_variation"] = terrain_variation
                    features["data_sources"].append("USGS National Map EPQS elevation")
                    features["feature_notes"]["terrain"] = terrain_notes
            except Exception as exc:
                logger.warning("USGS elevation lookup failed; using mock terrain signal: %s", exc)
                features["feature_notes"]["terrain"] = "USGS EPQS unavailable; used mock terrain signal."

            try:
                geologic_unit = _geologic_unit_from_usgs(client, lat, lng)
                if geologic_unit:
                    features["data_sources"].append("USGS MRData SGMC geologic unit")
                    features["feature_notes"]["geologic_unit"] = geologic_unit
            except Exception as exc:
                logger.warning("USGS geologic unit lookup failed: %s", exc)
                features["feature_notes"]["geologic_unit"] = "USGS geologic unit lookup unavailable."
    except Exception as exc:
        logger.warning("USGS client setup failed; using mock geospatial features: %s", exc)
        return _mock_features(lat, lng)

    if not features["data_sources"]:
        features["data_mode"] = "mock_fallback"
        features["data_sources"] = ["deterministic coordinate-based mock features"]

    return features


def run_simulation(lat: float, lng: float) -> dict:
    """Return geospatial signals for a location.

    With USE_MOCK_LLM=true, all signals are deterministic mock values. With
    USE_MOCK_LLM=false, the backend attempts real USGS feature lookups and falls
    back per-feature when a public service is unavailable.
    """
    if _env_bool("USE_MOCK_LLM", True):
        logger.info("Using mock geospatial feature signals")
        return _mock_features(lat, lng)

    logger.info("Using real geospatial feature lookups with mock fallback")
    return _real_features(lat, lng)
