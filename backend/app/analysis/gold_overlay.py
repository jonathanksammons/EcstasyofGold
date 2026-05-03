import json
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "gold_districts.json"


def _load_dataset() -> dict:
    with DATA_PATH.open("r", encoding="utf-8") as file:
        return json.load(file)


def _intersects_bbox(lat: float, lng: float, radius_meters: int, bbox: dict[str, float]) -> bool:
    radius_degrees = radius_meters / 111_320
    return (
        lat + radius_degrees >= bbox["south"]
        and lat - radius_degrees <= bbox["north"]
        and lng + radius_degrees >= bbox["west"]
        and lng - radius_degrees <= bbox["east"]
    )


def fetch_gold_overlay(bbox: dict[str, float], zoom: int) -> dict:
    """Return bundled approximate gold-producing district highlights."""
    dataset = _load_dataset()
    highlights = []

    for district in dataset["districts"]:
        lat = float(district["lat"])
        lng = float(district["lng"])
        radius_meters = int(district["radius_meters"])
        if not _intersects_bbox(lat, lng, radius_meters, bbox):
            continue

        highlights.append(
            {
                "lat": lat,
                "lng": lng,
                "radius_meters": radius_meters,
                "intensity": float(district.get("intensity", 0.35)),
                "record_count": int(district.get("record_count", 1)),
                "labels": [district["name"]],
                "state": district.get("state"),
                "source": district.get("source"),
            }
        )

    return {
        "highlights": highlights,
        "source": dataset["metadata"]["source"],
        "source_url": dataset["metadata"]["source_url"],
        "reference_url": dataset["metadata"]["reference_url"],
        "note": dataset["metadata"]["note"],
        "dataset_version": dataset["metadata"]["version"],
        "dataset_updated": dataset["metadata"]["updated"],
    }
