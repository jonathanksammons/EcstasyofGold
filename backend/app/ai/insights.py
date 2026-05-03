import json

from app.ai.llm_client import generate_structured_response


def _build_prompt(data: dict) -> str:
    prompt_payload = json.dumps(data, separators=(",", ":"), sort_keys=True)
    return f"""You are a data analysis system.

Given:
{prompt_payload}

Return ONLY valid JSON:

{{
  "summary": "...",
  "risk": "...",
  "reason": "...",
  "recommendation": "..."
}}

Keep responses concise."""


def generate_insights(data: dict) -> dict[str, str]:
    """Generate concise structured analysis from simulation and aggregate metrics."""
    return generate_structured_response(_build_prompt(data), data)
