# AI Geospatial Analysis Platform

A production-style MVP for AI-assisted geospatial screening.

The system adds a Chrome extension overlay to Google Maps. When a user selects or clicks a location, the extension sends coordinates to a FastAPI backend. The backend validates the coordinates, runs a deterministic mock simulation, aggregates simple metrics, generates structured AI-style insights, and returns JSON for the floating panel.

This project is currently a workflow and architecture prototype. It is not a real mineral discovery engine, geologic survey tool, or field recommendation system.

## What It Does

1. User opens Google Maps.
2. Chrome extension injects a floating `AI Geospatial` panel.
3. User clicks or selects a location.
4. Extension extracts latitude and longitude from Google Maps URL/DOM data.
5. Backend receives `lat` and `lng`.
6. Backend runs mock geospatial signals in mock mode, or attempts real USGS feature lookups in real mode.
7. Backend combines those signals into an overall score and risk level.
8. In real mode, OpenAI may add a bounded qualitative location prior when authoritative local evidence is sparse.
9. Mock LLM mode or OpenAI real mode returns structured insights.
10. Extension requests a bundled gold district overlay for the visible map area.
11. Extension displays the result, evidence summary, and low-yellow gold highlight areas.

For setup and run commands, see [SETUP.md](SETUP.md).

## Architecture

```text
Google Maps
  -> Chrome Extension content script
  -> FastAPI backend /analyze-location
  -> simulation engine
  -> metrics aggregator
  -> mock or real LLM insight generator
  -> structured JSON response
  -> floating extension panel
  -> bundled gold district overlay endpoint
  -> low-yellow canvas map highlights
```

Key directories:

- `extension/`: Manifest V3 Chrome extension.
- `backend/app/main.py`: FastAPI app, CORS, validation, logging, and route handling.
- `backend/app/simulation/engine.py`: deterministic mock signal generator.
- `backend/app/analysis/metrics.py`: score and risk aggregation.
- `backend/app/ai/llm_client.py`: mock LLM mode, OpenAI API wrapper, timeout/error handling, fallback logic.
- `backend/app/ai/insights.py`: compact structured prompt generation.

## Interpreting Results

Example panel output:

```text
Analysis Score
47 / 100

Risk Level
moderate

Summary
Mixed but potentially useful screening result that merits targeted review.

Reasoning
Gold evidence score is the primary positive driver at 0.55. Overall score is 0.47.
Terrain conditions appear manageable but should be checked locally.

Recommendation
Prioritize desktop validation with authoritative geology, ownership, and access layers.
```

### Analysis Score

The score is a normalized `0-100` display value derived from the backend `overall_score`, which ranges from `0.0` to `1.0`.

- `0-39`: weak screening result.
- `40-69`: mixed or moderate screening result.
- `70-100`: stronger screening result.

A score of `47 / 100` means the location is only mildly interesting in the mock model. It should not be treated as a strong signal.

### Risk Level

Risk level is a coarse operational/confidence label: `low`, `moderate`, or `high`.

It reflects uncertainty and site complexity from the mock signals. It does not mean legal, safety, environmental, financial, or field risk has actually been assessed.

### Gold Evidence Score

Gold evidence score is a normalized value from `0.0` to `1.0`.

In mock mode, it is a deterministic placeholder derived from the clicked coordinates. In real mode, the backend attempts to derive it from nearby USGS MRDS mineral records and falls back to the mock value if the public service is unavailable.

This value is still a screening score, not a verified probability of finding gold.

### Iron Signal

Iron signal is another simulated proxy value from `0.0` to `1.0`.

It represents how a future system might include geochemical, magnetic, spectral, or map-derived indicators. In this MVP, it is generated from deterministic coordinate-based logic.

### Terrain Variation

Terrain variation is a simulated proxy for local topographic complexity.

Higher values can increase the mock risk level because steep or variable terrain may make desktop review, access planning, or field validation harder.

### Summary

The summary is a short plain-English interpretation of the score and signals. It is designed for quick triage, not final decision-making.

### Reasoning

Reasoning explains which mock signal most influenced the result. It helps the user understand why the model produced the score.

### Recommendation

The recommendation gives a next step. For moderate or higher scores, it usually suggests desktop validation against real data sources before doing anything else.

Recommended validation layers include:

- authoritative geologic maps
- historical mining and claims data
- land ownership
- access roads and trails
- elevation, slope, and terrain data
- protected land boundaries
- field observations

## Gold District Overlay

The extension can draw low-yellow highlight circles over Google Maps for known gold-producing areas.

The overlay is a permanent app asset. It uses the bundled file:

```text
backend/app/data/gold_districts.json
```

The extension receives that data through the backend endpoint:

```text
POST /gold-district-overlay
```

The overlay is intentionally approximate:

- The app ships approximate gold-producing district centers and radii as static data.
- The dataset is intended to be stable and does not depend on live USGS requests.
- USGS MR-24 documents principal gold-mining districts, but its symbols are placed at approximate district centers rather than exact legal or geologic boundaries.
- The app draws low-yellow circles so the user can see known gold-producing areas without implying exact boundaries.

The overlay does not change the score by itself. It is a visual context layer.

## Mock vs Real LLM Mode

The backend defaults to mock LLM mode:

```text
USE_MOCK_LLM=true
```

Mock mode makes no OpenAI API calls and no external USGS feature calls. It returns deterministic mock geospatial values and deterministic structured insights. This keeps local development free, stable, and safe from accidental API spend.

Real LLM mode is enabled with:

```text
USE_MOCK_LLM=false
OPENAI_API_KEY=your-real-key
```

In real mode, the backend attempts USGS-backed feature lookups before generating insights. It uses USGS MRData MRDS records for nearby mineral occurrence context, USGS National Map EPQS for elevation-derived terrain variation, and USGS MRData SGMC for geologic unit context.

If those sources do not provide enough local evidence and a real OpenAI key is configured, OpenAI may add a bounded qualitative regional prior to the gold evidence score. That prior is explicitly labeled in `evidence.feature_notes.ai_location_prior`. It is not treated as verified data and is blended conservatively.

The OpenAI calls use compact JSON-only prompts, `temperature=0.2`, and low `max_tokens` values. If an external service fails, the backend falls back to mock data for that part.

## API Contract

### `POST /analyze-location`

Request:

```json
{
  "lat": 37.7749,
  "lng": -122.4194
}
```

Response:

```json
{
  "metrics": {
    "overall_score": 0.613,
    "risk_level": "moderate"
  },
  "evidence": {
    "signals": {
      "gold_probability": 0.697,
      "iron_signal": 0.463,
      "terrain_variation": 0.67
    },
    "data_mode": "mock",
    "data_sources": [
      "deterministic coordinate-based mock features"
    ],
    "feature_notes": {
      "gold_probability": "Mock placeholder for future gold evidence layers.",
      "iron_signal": "Mock placeholder for future iron/geophysical evidence layers.",
      "terrain_variation": "Mock placeholder for future elevation-derived terrain relief."
    }
  },
  "insights": {
    "summary": "Mixed but potentially useful screening result that merits targeted review.",
    "risk": "moderate",
    "reason": "Gold evidence score is the primary positive driver at 0.70. Overall score is 0.61. Terrain variation may complicate access and field validation.",
    "recommendation": "Prioritize desktop validation with authoritative geology, ownership, and access layers."
  }
}
```

Validation behavior:

- Valid numeric coordinates return `200`.
- Out-of-range coordinates return `422`.
- Strings, booleans, and extra fields return `422`.
- Rate-limited clients return `429`.

### `POST /gold-district-overlay`

Request:

```json
{
  "north": 38.1,
  "south": 37.5,
  "east": -121.9,
  "west": -122.8,
  "zoom": 10
}
```

Response:

```json
{
  "highlights": [
    {
      "lat": 37.91,
      "lng": -122.32,
      "radius_meters": 13400,
      "intensity": 0.42,
      "record_count": 5,
      "labels": ["Example MRDS site"]
    }
  ],
  "source": "Bundled approximate gold-producing district centers derived from USGS principal gold district references and USGS MRDS context",
  "source_url": "https://www.usgs.gov/maps/gold-united-states-exclusive-alaska-and-hawaii",
  "reference_url": "https://pubs.usgs.gov/publication/pp610",
  "note": "Low-yellow circles are permanent bundled app highlights. They are approximate district/area centers for visual context, not legal boundaries, claim boundaries, exact geologic polygons, or live USGS data.",
  "dataset_version": "2026-05-03-static-mvp",
  "dataset_updated": "2026-05-03"
}
```

## Security Model

Implemented:

- OpenAI API key is never exposed to the Chrome extension.
- Backend reads secrets from environment variables.
- Latitude and longitude are validated with Pydantic.
- Extra request fields are rejected.
- CORS is restricted for local development and extension origins.
- LLM output is constrained to structured JSON.
- Extension renders model output with `textContent`, not HTML injection.
- Basic in-memory rate limiting placeholder exists.
- OpenAI-derived location priors are labeled in the evidence object and are used only in real mode.
- Gold overlay highlights are bundled static app data derived from USGS references and are drawn as approximate visual context, not boundary data.

Not production-complete yet:

- No user authentication.
- No persistent distributed rate limiter.
- CORS should be pinned to the exact production extension ID.
- HTTPS/TLS is required for deployed environments.
- FastAPI docs should be disabled or protected in production.
- Docker should run as a non-root user before production deployment.
- Location logging should be reviewed for privacy requirements.

## Current Limitations

- Mock mode is deterministic and mock-based.
- Real mode depends on public USGS service availability and currently provides screening features, not a scientifically validated gold prospectivity model.
- The scores are not scientifically validated probabilities.
- Google Maps does not expose raw clicked coordinates through a stable public API, so coordinate extraction depends on URL and DOM patterns.
- The extension is intended for local development and prototype validation.
- The backend is not ready to expose publicly without authentication and stronger abuse controls.
- OpenAI location priors can be useful for broad context, but they are not evidence and should not replace authoritative datasets.

## Production Roadmap

Highest-value next steps:

1. Expand real geospatial feature layers beyond the initial USGS MRDS, EPQS, and SGMC integrations.
2. Add authentication between extension and backend.
3. Replace in-memory rate limiting with Redis or gateway-level controls.
4. Pin CORS to the production extension ID.
5. Add automated backend tests.
6. Add structured JSON logging and request IDs.
7. Add deployment configuration for HTTPS.
8. Add privacy rules for location logs and retention.
