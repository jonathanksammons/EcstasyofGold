import json
import logging

from app.ai.llm_client import real_structured_json_completion

logger = logging.getLogger(__name__)


def _clamp(value: float, minimum: float = 0.0, maximum: float = 1.0) -> float:
    return max(minimum, min(maximum, value))


def _as_float(value: object) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _is_sparse_evidence(features: dict) -> bool:
    notes = features.get("feature_notes", {})
    mineral_records = notes.get("mineral_records") if isinstance(notes, dict) else None
    if not isinstance(mineral_records, dict):
        return True
    return int(mineral_records.get("gold_mrds_records", 0) or 0) == 0


def _build_prior_prompt(lat: float, lng: float, features: dict) -> str:
    payload = {
        "location": {"lat": lat, "lng": lng},
        "current_features": features,
    }
    return f"""You are a cautious geospatial screening analyst.

The system has sparse or incomplete authoritative data for this point.
Use only broad regional geologic/geographic context you can reasonably infer from the coordinates and supplied feature notes.
Do not claim verified gold presence. Do not invent mine names, claims, owners, or survey results.

Given:
{json.dumps(payload, separators=(",", ":"), sort_keys=True)}

Return ONLY valid JSON:

{{
  "gold_prior": 0.0,
  "confidence": "low",
  "reason": "...",
  "data_limitations": "..."
}}

Rules:
- gold_prior must be a number from 0 to 1.
- confidence must be "low", "moderate", or "high".
- Prefer low confidence when authoritative local evidence is missing.
- Keep reason and data_limitations concise."""


def apply_location_prior(lat: float, lng: float, features: dict) -> dict:
    """Blend an optional real-LLM regional prior into sparse real-mode features."""
    if features.get("data_mode") == "mock" or not _is_sparse_evidence(features):
        return features

    prior = real_structured_json_completion(
        _build_prior_prompt(lat, lng, features),
        max_tokens=160,
    )
    if not prior:
        return features

    gold_prior = _as_float(prior.get("gold_prior"))
    if gold_prior is None:
        return features

    confidence = str(prior.get("confidence", "low")).lower()
    blend_weight = {"low": 0.15, "moderate": 0.25, "high": 0.35}.get(confidence, 0.15)
    original = float(features["gold_probability"])
    adjusted = _clamp((original * (1 - blend_weight)) + (_clamp(gold_prior) * blend_weight))

    updated = dict(features)
    updated["gold_probability"] = round(adjusted, 3)
    updated.setdefault("data_sources", []).append("OpenAI qualitative regional prior")
    updated.setdefault("feature_notes", {})["ai_location_prior"] = {
        "original_gold_probability": round(original, 3),
        "gold_prior": round(_clamp(gold_prior), 3),
        "blend_weight": blend_weight,
        "confidence": confidence,
        "reason": str(prior.get("reason", ""))[:500],
        "data_limitations": str(prior.get("data_limitations", ""))[:500],
    }

    logger.info("Applied OpenAI location prior with confidence=%s", confidence)
    return updated
