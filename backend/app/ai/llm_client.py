import json
import logging
import os
import re

from openai import APIConnectionError, APITimeoutError, OpenAI, OpenAIError

logger = logging.getLogger(__name__)

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class LLMClientError(RuntimeError):
    """Raised when the LLM service is unavailable or misconfigured."""


def _env_bool(name: str, default: bool) -> bool:
    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    return raw_value.strip().lower() in {"1", "true", "yes", "on"}


def _has_real_api_key(api_key: str | None) -> bool:
    if not api_key:
        return False
    return api_key.strip() not in {"your-openai-api-key", "sk-your-key-here"}


def _sanitize_text(value: object, *, max_length: int = 500) -> str:
    cleaned = _CONTROL_CHARS.sub("", str(value)).strip()
    return cleaned[:max_length]


def _coerce_insights(value: dict[str, object]) -> dict[str, str]:
    insights = {
        "summary": _sanitize_text(value.get("summary", "")),
        "risk": _sanitize_text(value.get("risk", "")),
        "reason": _sanitize_text(value.get("reason", "")),
        "recommendation": _sanitize_text(value.get("recommendation", "")),
    }
    if not all(insights.values()):
        raise LLMClientError("LLM response omitted required insight fields")
    return insights


def _mock_response(data: dict) -> dict[str, str]:
    metrics = data["metrics"]
    simulation = data["simulation"]

    score = float(metrics["overall_score"])
    risk_level = str(metrics["risk_level"])
    gold = float(simulation["gold_probability"])
    iron = float(simulation["iron_signal"])
    terrain = float(simulation["terrain_variation"])
    data_mode = str(simulation.get("data_mode", "mock"))

    if score >= 0.7:
        summary = "Strong gold screening result with multiple favorable signal indicators."
    elif score >= 0.45:
        summary = "Mixed but potentially useful gold screening result that merits targeted review."
    else:
        summary = "Weak gold screening result with limited supporting indicators."

    if terrain >= 0.65:
        terrain_note = "Terrain variation may complicate access and field validation."
    elif terrain >= 0.4:
        terrain_note = "Terrain conditions appear manageable but should be checked locally."
    else:
        terrain_note = "Terrain variation appears comparatively low for initial review."

    if gold >= iron:
        signal_note = f"Gold evidence score is the primary positive driver at {gold:.2f}."
    else:
        signal_note = f"Iron signal is the strongest modeled indicator at {iron:.2f}."

    if data_mode == "mock":
        mode_note = "This is mock data."
    elif data_mode == "mock_fallback":
        mode_note = "USGS lookups were attempted, but this result uses fallback mock values."
    else:
        mode_note = "This uses available USGS feature lookups with fallback where needed."
    recommendation = (
        "Prioritize desktop validation with authoritative geology, ownership, and access layers."
        if score >= 0.45
        else "Keep as a low-priority candidate unless external datasets add stronger support."
    )

    logger.info("Using mock LLM response")
    return {
        "summary": summary,
        "risk": risk_level,
        "reason": f"{signal_note} Overall score is {score:.2f}. {terrain_note} {mode_note}",
        "recommendation": recommendation,
    }


def _extract_json_object(content: str) -> dict[str, object]:
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        start = content.find("{")
        end = content.rfind("}")
        if start < 0 or end <= start:
            raise LLMClientError("LLM returned non-JSON content")
        parsed = json.loads(content[start : end + 1])

    if not isinstance(parsed, dict):
        raise LLMClientError("LLM returned JSON that is not an object")
    return parsed


def real_structured_json_completion(
    prompt: str,
    *,
    model: str | None = None,
    timeout_seconds: float = 8.0,
    max_tokens: int = 180,
) -> dict[str, object] | None:
    """Call OpenAI for optional structured JSON without mock fallback."""
    if _env_bool("USE_MOCK_LLM", True):
        return None

    api_key = os.getenv("OPENAI_API_KEY")
    if not _has_real_api_key(api_key):
        logger.info("Skipping real OpenAI JSON completion because OPENAI_API_KEY is not configured")
        return None

    selected_model = model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    client = OpenAI(api_key=api_key, timeout=timeout_seconds)

    try:
        logger.info("Using real OpenAI JSON completion with model=%s", selected_model)
        completion = client.chat.completions.create(
            model=selected_model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=max_tokens,
        )
    except (APITimeoutError, APIConnectionError, OpenAIError) as exc:
        logger.warning("OpenAI JSON completion failed: %s", exc)
        return None

    content = completion.choices[0].message.content if completion.choices else None
    if not content:
        return None

    try:
        return _extract_json_object(content)
    except (json.JSONDecodeError, LLMClientError) as exc:
        logger.warning("OpenAI JSON completion returned invalid JSON: %s", exc)
        return None


def generate_structured_response(
    prompt: str,
    data: dict,
    *,
    model: str | None = None,
    timeout_seconds: float = 8.0,
    max_tokens: int = 150,
) -> dict[str, str]:
    """Return structured insights from mock mode or the OpenAI API."""
    if _env_bool("USE_MOCK_LLM", True):
        return _mock_response(data)

    api_key = os.getenv("OPENAI_API_KEY")
    if not _has_real_api_key(api_key):
        logger.warning("OPENAI_API_KEY is not configured; falling back to mock LLM")
        return _mock_response(data)

    selected_model = model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    client = OpenAI(api_key=api_key, timeout=timeout_seconds)

    try:
        logger.info("Using real OpenAI LLM response with model=%s", selected_model)
        completion = client.chat.completions.create(
            model=selected_model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=max_tokens,
        )
    except (APITimeoutError, APIConnectionError) as exc:
        logger.warning("OpenAI request failed due to network or timeout: %s", exc)
        return _mock_response(data)
    except OpenAIError as exc:
        logger.warning("OpenAI request failed: %s", exc)
        return _mock_response(data)

    content = completion.choices[0].message.content if completion.choices else None
    if not content:
        logger.warning("OpenAI returned an empty response; falling back to mock LLM")
        return _mock_response(data)

    try:
        return _coerce_insights(_extract_json_object(content))
    except (json.JSONDecodeError, LLMClientError) as exc:
        logger.warning("OpenAI returned invalid structured JSON: %s", exc)
        return _mock_response(data)
