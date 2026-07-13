"""Load product profiles for pipeline configuration."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

PROFILES_DIR = Path(__file__).resolve().parent.parent / "profiles"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class SearchProfile(StrictModel):
    search_terms_ref: str | None = None
    extra_terms: list[str] = Field(default_factory=list)
    avoid_terms: list[str] = Field(default_factory=list)
    max_queries: int = 8


class ExtractionProfile(StrictModel):
    requested_paths: list[str]


class ConsolidationProfile(StrictModel):
    system_prompt_ref: str
    output_schema: str = "scheda-tecnica-v1"


class PublishGateProfile(StrictModel):
    min_confidence: float = 0.75
    block_on_conflict: bool = True
    require_official_source_for: list[str] = Field(default_factory=list)


class TransformProfile(StrictModel):
    vocabulary_dir: str = "schemas/vocabularies"
    envelope_schema: str = "scheda-tecnica-envelope-v1"


class ProductProfile(StrictModel):
    profile: str
    scheda_schema: str = Field(alias="schema")
    description: str | None = None
    search: SearchProfile = Field(default_factory=SearchProfile)
    extraction: ExtractionProfile
    consolidation: ConsolidationProfile
    publish_gate: PublishGateProfile = Field(default_factory=PublishGateProfile)
    transform: TransformProfile = Field(default_factory=TransformProfile)


def load_profile(name: str, base_dir: Path | None = None) -> ProductProfile:
    base = base_dir or PROFILES_DIR
    path = base / f"{name}.yaml"
    payload: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return ProductProfile.model_validate(payload)


def profile_fields_csv(profile: ProductProfile) -> str:
    return ",".join(profile.extraction.requested_paths)
