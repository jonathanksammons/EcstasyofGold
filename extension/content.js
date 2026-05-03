(function () {
  const API_URL = "http://localhost:8000/analyze-location";
  const OVERLAY_URL = "http://localhost:8000/gold-district-overlay";
  const PANEL_ID = "geo-ai-analysis-panel";
  const OVERLAY_ID = "geo-ai-gold-overlay";
  const CLICK_DEBOUNCE_MS = 350;
  const TILE_SIZE = 256;

  let clickTimer = null;
  let lastRequestKey = "";
  let lastOverlayKey = "";

  function ensurePanel() {
    let panel = document.getElementById(PANEL_ID);
    if (panel) {
      return panel;
    }

    panel = document.createElement("aside");
    panel.id = PANEL_ID;
    panel.innerHTML = `
      <div class="geo-ai-panel-header">
        <div>
          <div class="geo-ai-eyebrow">Location Analysis</div>
          <h2>AI Geospatial</h2>
        </div>
        <button type="button" class="geo-ai-close" aria-label="Close analysis panel">&times;</button>
      </div>
      <div class="geo-ai-status">Click a visible map location to analyze it.</div>
      <div class="geo-ai-results" hidden>
        <section>
          <h3>Analysis Score</h3>
          <p class="geo-ai-score">--</p>
        </section>
        <section>
          <h3>Risk Level</h3>
          <p class="geo-ai-risk">--</p>
        </section>
        <section>
          <h3>AI Insights</h3>
          <p class="geo-ai-insights"></p>
        </section>
        <section>
          <h3>Evidence</h3>
          <p class="geo-ai-evidence"></p>
        </section>
        <section>
          <h3>Gold District Overlay</h3>
          <p class="geo-ai-overlay-status">Low-yellow areas use official USGS records when available.</p>
        </section>
      </div>
    `;

    panel.querySelector(".geo-ai-close").addEventListener("click", () => {
      panel.remove();
    });

    document.documentElement.appendChild(panel);
    return panel;
  }

  function ensureOverlayCanvas() {
    let canvas = document.getElementById(OVERLAY_ID);
    if (canvas) {
      return canvas;
    }

    canvas = document.createElement("canvas");
    canvas.id = OVERLAY_ID;
    document.documentElement.appendChild(canvas);
    return canvas;
  }

  function setOverlayStatus(message) {
    const panel = ensurePanel();
    const status = panel.querySelector(".geo-ai-overlay-status");
    if (status) {
      status.textContent = message;
    }
  }

  function setLoading(lat, lng) {
    const panel = ensurePanel();
    panel.querySelector(".geo-ai-status").textContent = `Analyzing ${lat.toFixed(5)}, ${lng.toFixed(5)}...`;
    panel.querySelector(".geo-ai-results").hidden = true;
  }

  function setError(message) {
    const panel = ensurePanel();
    panel.querySelector(".geo-ai-status").textContent = message;
    panel.querySelector(".geo-ai-results").hidden = true;
  }

  function setResults(data) {
    const panel = ensurePanel();
    const score = Number(data.metrics?.overall_score ?? 0);
    const risk = String(data.metrics?.risk_level ?? "unknown");
    const insights = data.insights ?? {};
    const evidence = data.evidence ?? {};
    const signals = evidence.signals ?? {};
    const insightText = [
      insights.summary ? `Summary: ${insights.summary}` : "",
      insights.risk ? `Risk: ${insights.risk}` : "",
      insights.reason ? `Reasoning: ${insights.reason}` : "",
      insights.recommendation ? `Recommendation: ${insights.recommendation}` : ""
    ].filter(Boolean).join("\n\n");
    const evidenceText = [
      evidence.data_mode ? `Mode: ${evidence.data_mode}` : "",
      Number.isFinite(Number(signals.gold_probability)) ? `Gold evidence: ${Number(signals.gold_probability).toFixed(2)}` : "",
      Number.isFinite(Number(signals.iron_signal)) ? `Iron signal: ${Number(signals.iron_signal).toFixed(2)}` : "",
      Number.isFinite(Number(signals.terrain_variation)) ? `Terrain variation: ${Number(signals.terrain_variation).toFixed(2)}` : "",
      Array.isArray(evidence.data_sources) && evidence.data_sources.length ? `Sources: ${evidence.data_sources.join(", ")}` : ""
    ].filter(Boolean).join("\n");

    panel.querySelector(".geo-ai-status").textContent = "Analysis complete";
    panel.querySelector(".geo-ai-score").textContent = `${Math.round(score * 100)} / 100`;
    panel.querySelector(".geo-ai-risk").textContent = risk;
    panel.querySelector(".geo-ai-risk").dataset.risk = risk;
    panel.querySelector(".geo-ai-insights").textContent = insightText || "No insights returned.";
    panel.querySelector(".geo-ai-evidence").textContent = evidenceText || "No evidence details returned.";
    panel.querySelector(".geo-ai-results").hidden = false;
  }

  function parseLatLngFromText(value) {
    if (!value) {
      return null;
    }

    const patterns = [
      /@(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?),/,
      /[?&](?:query|q|ll)=(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)(?:&|$)/,
      /!3d(-?\d+(?:\.\d+)?)!4d(-?\d+(?:\.\d+)?)/,
      /(-?\d{1,2}\.\d{4,}),\s*(-?\d{1,3}\.\d{4,})/
    ];

    for (const pattern of patterns) {
      const match = value.match(pattern);
      if (match) {
        const lat = Number(match[1]);
        const lng = Number(match[2]);
        if (Number.isFinite(lat) && Number.isFinite(lng) && lat >= -90 && lat <= 90 && lng >= -180 && lng <= 180) {
          return { lat, lng };
        }
      }
    }

    return null;
  }

  function parseMapView() {
    const match = document.location.href.match(/@(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?),(\d+(?:\.\d+)?)z/);
    if (!match) {
      return null;
    }

    const lat = Number(match[1]);
    const lng = Number(match[2]);
    const zoom = Math.round(Number(match[3]));
    if (!Number.isFinite(lat) || !Number.isFinite(lng) || !Number.isFinite(zoom)) {
      return null;
    }

    return { lat, lng, zoom };
  }

  function latLngToWorld(lat, lng, zoom) {
    const scale = TILE_SIZE * Math.pow(2, zoom);
    const sinLat = Math.sin((Math.max(-85.05112878, Math.min(85.05112878, lat)) * Math.PI) / 180);
    return {
      x: ((lng + 180) / 360) * scale,
      y: (0.5 - Math.log((1 + sinLat) / (1 - sinLat)) / (4 * Math.PI)) * scale
    };
  }

  function worldToLatLng(x, y, zoom) {
    const scale = TILE_SIZE * Math.pow(2, zoom);
    const lng = (x / scale) * 360 - 180;
    const n = Math.PI - (2 * Math.PI * y) / scale;
    const lat = (180 / Math.PI) * Math.atan(Math.sinh(n));
    return { lat, lng };
  }

  function bboxForView(view) {
    const center = latLngToWorld(view.lat, view.lng, view.zoom);
    const halfWidth = window.innerWidth / 2;
    const halfHeight = window.innerHeight / 2;
    const northwest = worldToLatLng(center.x - halfWidth, center.y - halfHeight, view.zoom);
    const southeast = worldToLatLng(center.x + halfWidth, center.y + halfHeight, view.zoom);

    return {
      north: Math.max(northwest.lat, southeast.lat),
      south: Math.min(northwest.lat, southeast.lat),
      west: Math.max(-180, Math.min(northwest.lng, southeast.lng)),
      east: Math.min(180, Math.max(northwest.lng, southeast.lng)),
      zoom: view.zoom
    };
  }

  function projectToScreen(lat, lng, view) {
    const center = latLngToWorld(view.lat, view.lng, view.zoom);
    const point = latLngToWorld(lat, lng, view.zoom);
    return {
      x: window.innerWidth / 2 + (point.x - center.x),
      y: window.innerHeight / 2 + (point.y - center.y)
    };
  }

  function metersToPixels(meters, lat, zoom) {
    const metersPerPixel = (156543.03392 * Math.cos((lat * Math.PI) / 180)) / Math.pow(2, zoom);
    return metersPerPixel > 0 ? meters / metersPerPixel : 0;
  }

  function drawGoldOverlay(view, overlay) {
    const canvas = ensureOverlayCanvas();
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(window.innerWidth * ratio);
    canvas.height = Math.round(window.innerHeight * ratio);
    canvas.style.width = `${window.innerWidth}px`;
    canvas.style.height = `${window.innerHeight}px`;

    const context = canvas.getContext("2d");
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, window.innerWidth, window.innerHeight);

    const highlights = Array.isArray(overlay.highlights) ? overlay.highlights : [];
    for (const highlight of highlights) {
      const screen = projectToScreen(Number(highlight.lat), Number(highlight.lng), view);
      const radius = Math.max(12, Math.min(160, metersToPixels(Number(highlight.radius_meters), Number(highlight.lat), view.zoom)));
      const alpha = Math.max(0.14, Math.min(0.30, 0.12 + Number(highlight.intensity || 0.2) * 0.14));

      context.beginPath();
      context.arc(screen.x, screen.y, radius, 0, Math.PI * 2);
      context.fillStyle = `rgba(250, 204, 21, ${alpha})`;
      context.fill();
      context.lineWidth = 1.5;
      context.strokeStyle = "rgba(202, 138, 4, 0.45)";
      context.stroke();
    }

    setOverlayStatus(
      highlights.length
        ? `${highlights.length} USGS gold highlight area${highlights.length === 1 ? "" : "s"} shown.`
        : (overlay.note || "No USGS gold highlights found in this view.")
    );
  }

  async function updateGoldOverlay(coordinates) {
    const view = parseMapView() || { lat: coordinates.lat, lng: coordinates.lng, zoom: 10 };
    const bbox = bboxForView(view);
    const overlayKey = `${bbox.north.toFixed(3)}:${bbox.south.toFixed(3)}:${bbox.east.toFixed(3)}:${bbox.west.toFixed(3)}:${bbox.zoom}`;
    if (overlayKey === lastOverlayKey) {
      return;
    }

    lastOverlayKey = overlayKey;
    setOverlayStatus("Loading USGS gold district overlay...");

    try {
      const response = await fetch(OVERLAY_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(bbox)
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(data.detail || `Overlay returned ${response.status}`);
      }
      drawGoldOverlay(view, data);
    } catch (error) {
      lastOverlayKey = "";
      setOverlayStatus(`Overlay unavailable: ${error.message}`);
    }
  }

  function readCoordinatesFromDom() {
    const candidates = [
      document.location.href,
      document.querySelector("meta[itemprop='image']")?.content,
      ...Array.from(document.querySelectorAll("a[href*='!3d'], a[href*='@'], a[href*='query=']"))
        .slice(0, 40)
        .map((element) => element.href)
    ];

    for (const candidate of candidates) {
      const coordinates = parseLatLngFromText(candidate);
      if (coordinates) {
        return coordinates;
      }
    }

    return null;
  }

  async function analyzeLocation(coordinates) {
    const requestKey = `${coordinates.lat.toFixed(6)}:${coordinates.lng.toFixed(6)}`;
    if (requestKey === lastRequestKey) {
      return;
    }

    lastRequestKey = requestKey;
    setLoading(coordinates.lat, coordinates.lng);

    try {
      const response = await fetch(API_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(coordinates)
      });

      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(data.detail || `Backend returned ${response.status}`);
      }

      setResults(data);
      updateGoldOverlay(coordinates);
    } catch (error) {
      lastRequestKey = "";
      setError(`Analysis failed: ${error.message}`);
    }
  }

  function handleMapClick(event) {
    if (event.target.closest(`#${PANEL_ID}`)) {
      return;
    }

    window.clearTimeout(clickTimer);
    clickTimer = window.setTimeout(() => {
      const coordinates = readCoordinatesFromDom();
      if (!coordinates) {
        setError("Could not detect coordinates from Google Maps. Select a place or zoom level that updates the URL, then click again.");
        return;
      }
      analyzeLocation(coordinates);
    }, CLICK_DEBOUNCE_MS);
  }

  ensurePanel();
  ensureOverlayCanvas();
  document.addEventListener("click", handleMapClick, true);
  window.addEventListener("resize", () => {
    lastOverlayKey = "";
  });
})();
