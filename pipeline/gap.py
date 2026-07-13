"""Gap analysis: which schema paths still need research."""

from __future__ import annotations

from dataclasses import dataclass

from models.search_terms import QueryGroup, SearchTermsConfig
from pipeline.state import ResearchState


@dataclass(frozen=True)
class PriorityGroup:
    name: str
    terms: list[str]
    missing_paths: list[str]
    hints: dict[str, str]


def prioritized_groups(
    state: ResearchState,
    search_terms: SearchTermsConfig,
) -> list[PriorityGroup]:
    missing = set(state.missing_paths())
    groups: list[PriorityGroup] = []

    for group in search_terms.query_groups:
        group_missing = [path for path in group.schema_ids if path in missing]
        if not group_missing:
            continue
        hints = search_terms.extract_hints_for(group_missing)
        groups.append(
            PriorityGroup(
                name=group.name,
                terms=list(group.terms),
                missing_paths=group_missing,
                hints=hints,
            )
        )

    covered = {path for group in groups for path in group.missing_paths}
    orphan_paths = sorted(missing - covered)
    if orphan_paths:
        groups.append(
            PriorityGroup(
                name="altri_campi",
                terms=[],
                missing_paths=orphan_paths,
                hints=search_terms.extract_hints_for(orphan_paths),
            )
        )

    return groups


def should_continue(
    state: ResearchState,
    *,
    max_turns: int,
    max_tavily_calls: int,
    max_firecrawl_calls: int,
    min_missing_to_continue: int,
    turn_index: int,
) -> bool:
    if turn_index >= max_turns:
        return False
    if state.tavily_calls >= max_tavily_calls:
        return False
    if state.firecrawl_calls >= max_firecrawl_calls:
        return False
    if len(state.missing_paths()) < min_missing_to_continue:
        return False
    return True
