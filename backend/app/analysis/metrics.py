def _clamp(value: float, minimum: float = 0.0, maximum: float = 1.0) -> float:
    return max(minimum, min(maximum, value))


def aggregate_metrics(simulation_output: dict[str, float]) -> dict[str, float | str]:
    """Aggregate simulation signals into a compact prospectivity score and risk label."""
    gold = simulation_output["gold_probability"]
    iron = simulation_output["iron_signal"]
    terrain = simulation_output["terrain_variation"]

    overall_score = _clamp((0.56 * gold) + (0.26 * iron) + (0.18 * terrain))

    operational_risk = _clamp((0.48 * terrain) + (0.24 * iron) + (0.28 * (1 - gold)))
    if operational_risk >= 0.68:
        risk_level = "high"
    elif operational_risk >= 0.42:
        risk_level = "moderate"
    else:
        risk_level = "low"

    return {
        "overall_score": round(overall_score, 3),
        "risk_level": risk_level,
    }
