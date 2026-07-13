"""Persist run artifacts to disk."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from models.scheda_tecnica import SchedaTecnicaEnvelope
from pipeline.extract import ExtractionResult
from pipeline.settings import Settings
from pipeline.state import ResearchState, TurnLog


def run_dir(settings: Settings, run_id: str) -> Path:
    path = settings.artifacts_dir / run_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_config(settings: Settings, state: ResearchState) -> Path:
    directory = run_dir(settings, state.run_id)
    path = directory / "config.json"
    path.write_text(
        json.dumps(state.to_config_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def append_turn(settings: Settings, state: ResearchState, turn: TurnLog) -> Path:
    directory = run_dir(settings, state.run_id)
    path = directory / "turns.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(turn.model_dump_json() + "\n")
    return path


def write_sources(settings: Settings, state: ResearchState) -> Path:
    directory = run_dir(settings, state.run_id) / "sources"
    directory.mkdir(parents=True, exist_ok=True)
    index: list[dict[str, Any]] = []

    for index_no, (url, source) in enumerate(
        sorted(state.sources.items(), key=lambda item: item[1].turn_index),
        start=1,
    ):
        slug = f"{index_no:02d}"
        md_path = directory / f"{slug}.md"
        meta_path = directory / f"{slug}.json"
        md_path.write_text(source.markdown, encoding="utf-8")
        meta = source.model_dump()
        meta_path.write_text(
            json.dumps(meta, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        index.append({"file": slug, **meta})

    index_path = directory / "index.json"
    index_path.write_text(
        json.dumps(index, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return index_path


def write_extractions(
    settings: Settings,
    state: ResearchState,
    result: ExtractionResult,
) -> Path:
    directory = run_dir(settings, state.run_id)
    path = directory / "field_extractions.json"
    path.write_text(
        result.model_dump_json(indent=2),
        encoding="utf-8",
    )
    return path


def write_envelope(
    settings: Settings,
    state: ResearchState,
    envelope: SchedaTecnicaEnvelope,
) -> Path:
    directory = run_dir(settings, state.run_id)
    path = directory / "envelope.json"
    path.write_text(
        json.dumps(envelope.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path
