"""Orchestrate multi-turn MCP research and final extraction."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from openai import AsyncOpenAI

from models.profile import ProductProfile, load_profile
from models.scheda_tecnica import SchedaTecnicaEnvelope
from models.search_terms import SearchTermsConfig, load_search_terms
from pipeline import artifacts as artifact_store
from pipeline import log as progress
from pipeline.envelope import build_envelope
from pipeline.extract import extract_fields
from pipeline.gap import prioritized_groups, should_continue
from pipeline.mcp_agent import run_research_turn
from pipeline.prompts import (
    baseline_queries_for_target,
    build_system_prompt,
    build_turn_prompt,
)
from pipeline.settings import Settings, load_settings
from pipeline.state import ResearchState, new_run_id, normalize_url


@dataclass(frozen=True)
class PipelineResult:
    state: ResearchState
    envelope: SchedaTecnicaEnvelope
    envelope_path: Path
    artifacts_dir: Path


async def run_pipeline(
    *,
    manufacturer: str,
    model: str,
    market: str | None = None,
    profile_name: str = "cimatrice",
    official_domains: list[str] | None = None,
    settings: Settings | None = None,
    output_path: Path | None = None,
) -> PipelineResult:
    settings = settings or load_settings()
    profile = load_profile(profile_name)
    search_terms_path = profile.search.search_terms_ref or (
        f"schemas/search-terms/{profile_name}.yaml"
    )
    search_terms = load_search_terms(search_terms_path)

    domains = [normalize_url(d) for d in (official_domains or [])]
    state = ResearchState(
        run_id=new_run_id(),
        manufacturer=manufacturer,
        model=model,
        market=market,
        official_domains=domains,
        requested_paths=list(profile.extraction.requested_paths),
    )

    progress.log_section(
        f"Run {state.run_id[:8]} — {manufacturer} {model}"
        + (f" ({market})" if market else "")
    )
    progress.log(
        f"Budget: {settings.budget.max_turns} turni, "
        f"{settings.budget.max_tavily_calls} tavily, "
        f"{settings.budget.max_firecrawl_calls} firecrawl"
    )
    progress.log(f"Artifacts: {settings.artifacts_dir / state.run_id}")

    artifact_store.write_config(settings, state)
    system_prompt = build_system_prompt(profile, search_terms)
    baseline = baseline_queries_for_target(
        profile,
        search_terms,
        manufacturer=manufacturer,
        model=model,
        market=market,
        official_domains=domains,
    )

    client = AsyncOpenAI(
        api_key=settings.openai_api_key,
        timeout=settings.request_timeout_seconds,
    )

    turn_index = 0
    while should_continue(
        state,
        max_turns=settings.budget.max_turns,
        max_tavily_calls=settings.budget.max_tavily_calls,
        max_firecrawl_calls=settings.budget.max_firecrawl_calls,
        min_missing_to_continue=settings.budget.min_missing_to_continue,
        turn_index=turn_index,
    ):
        is_baseline = turn_index == 0
        groups = prioritized_groups(state, search_terms)
        missing_count = len(state.missing_paths())

        progress.log_section(
            f"Turno {turn_index + 1}/{settings.budget.max_turns}"
            + (" — baseline" if is_baseline else " — follow-up")
            + f" ({missing_count} campi mancanti)"
        )

        if is_baseline:
            progress.log(f"{len(baseline)} query baseline suggerite:")
            for query in baseline[:8]:
                progress.log(f"  • {query}")
            if len(baseline) > 8:
                progress.log(f"  • ... e altre {len(baseline) - 8}")
        elif groups:
            top_group = groups[0]
            progress.log(
                f"Priorità: gruppo '{top_group.name}' "
                f"({len(top_group.missing_paths)} campi)"
            )

        user_prompt = build_turn_prompt(
            state,
            turn_index=turn_index,
            is_baseline=is_baseline,
            baseline_queries=baseline if is_baseline else [],
            priority_groups=groups,
            budget=settings.budget,
            settings=settings,
        )
        turn = await run_research_turn(
            client,
            settings,
            state,
            turn_index=turn_index,
            user_prompt=user_prompt,
            system_prompt=system_prompt,
            suggested_queries=baseline if is_baseline else [],
            max_turns=settings.budget.max_turns,
        )
        artifact_store.append_turn(settings, state, turn)
        turn_index += 1

    progress.log_section("Estrazione strutturata finale")
    progress.log_waiting("analisi fonti raccolte...")
    extraction = await extract_fields(client, settings, state)
    progress.log(f"{len(extraction.fields)} campi estratti")

    artifact_store.write_extractions(settings, state, extraction)
    artifact_store.write_sources(settings, state)

    progress.log_waiting("costruzione envelope e normalizzazione vocabolari...")
    envelope = build_envelope(
        state,
        extraction,
        min_confidence=profile.publish_gate.min_confidence,
    )
    envelope_path = artifact_store.write_envelope(settings, state, envelope)

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(envelope.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        progress.log(f"Output scritto: {output_path}")

    progress.log(
        f"Completato — {len(state.sources)} fonti, "
        f"{len(envelope.unresolved_paths)} unresolved_paths"
    )

    return PipelineResult(
        state=state,
        envelope=envelope,
        envelope_path=envelope_path,
        artifacts_dir=settings.artifacts_dir / state.run_id,
    )
