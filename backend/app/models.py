from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LocationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lat: float = Field(..., ge=-90, le=90, description="Latitude in decimal degrees")
    lng: float = Field(..., ge=-180, le=180, description="Longitude in decimal degrees")

    @field_validator("lat", "lng", mode="before")
    @classmethod
    def coordinate_must_be_numeric(cls, value: object) -> object:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Coordinate must be a number")
        return value


class GoldOverlayRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    north: float = Field(..., ge=-90, le=90)
    south: float = Field(..., ge=-90, le=90)
    east: float = Field(..., ge=-180, le=180)
    west: float = Field(..., ge=-180, le=180)
    zoom: int = Field(..., ge=1, le=22)

    @field_validator("north", "south", "east", "west", mode="before")
    @classmethod
    def bounds_must_be_numeric(cls, value: object) -> object:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Bounds must be numbers")
        return value


class SimulationResult(BaseModel):
    gold_probability: float = Field(..., ge=0, le=1)
    iron_signal: float = Field(..., ge=0, le=1)
    terrain_variation: float = Field(..., ge=0, le=1)


class MetricsResult(BaseModel):
    overall_score: float = Field(..., ge=0, le=1)
    risk_level: Literal["low", "moderate", "high"]


class InsightResult(BaseModel):
    summary: str
    risk: str
    reason: str
    recommendation: str


class EvidenceResult(BaseModel):
    signals: dict[str, float]
    data_mode: str
    data_sources: list[str]
    feature_notes: dict[str, object]


class AnalyzeLocationResponse(BaseModel):
    metrics: MetricsResult
    evidence: EvidenceResult
    insights: InsightResult
