"""Load web search terms decoupled from extraction schema IDs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

SEARCH_TERMS_DIR = Path(__file__).resolve().parent.parent / "schemas" / "search-terms"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class FieldSearchConfig(StrictModel):
    search_terms: list[str] = Field(default_factory=list)
    extract_hint: str | None = None


class QueryGroup(StrictModel):
    name: str
    terms: list[str] = Field(default_factory=list)
    schema_ids: list[str] = Field(default_factory=list)


class SearchTermsConfig(StrictModel):
    version: str
    profile: str
    description: str | None = None
    baseline_queries: list[str] = Field(default_factory=list)
    query_groups: list[QueryGroup] = Field(default_factory=list)
    fields: dict[str, FieldSearchConfig] = Field(default_factory=dict)

    def extract_hints_for(self, schema_ids: list[str]) -> dict[str, str]:
        hints: dict[str, str] = {}
        for schema_id in schema_ids:
            field = self.fields.get(schema_id)
            if field and field.extract_hint:
                hints[schema_id] = field.extract_hint
        return hints

    def all_search_terms(self) -> list[str]:
        terms: list[str] = []
        for group in self.query_groups:
            terms.extend(group.terms)
        for field in self.fields.values():
            terms.extend(field.search_terms)
        return terms


def load_search_terms(
    path: Path | str,
    *,
    base_dir: Path | None = None,
) -> SearchTermsConfig:
    file_path = Path(path)
    if not file_path.is_absolute():
        root = base_dir or Path(__file__).resolve().parent.parent
        file_path = root / file_path
    payload: dict[str, Any] = yaml.safe_load(file_path.read_text(encoding="utf-8"))
    return SearchTermsConfig.model_validate(payload)


def load_search_terms_for_profile(profile_name: str) -> SearchTermsConfig:
    return load_search_terms(SEARCH_TERMS_DIR / f"{profile_name}.yaml")


def _format_query_template(
    template: str,
    *,
    manufacturer: str,
    model: str,
    market: str | None,
) -> str:
    entity = f'"{manufacturer} {model}"'
    market_suffix = f" {market}" if market else ""
    return template.format(
        entity=entity,
        manufacturer=manufacturer,
        model=model,
        market=market or "",
        market_suffix=market_suffix,
    )


def unique_preserve_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def build_search_queries(
    *,
    manufacturer: str,
    model: str,
    market: str | None,
    official_domains: list[str],
    max_queries: int,
    search_terms: SearchTermsConfig,
    extra_terms: list[str] | None = None,
) -> list[str]:
    """Build Tavily queries using web-facing terms, not schema path IDs."""
    entity = f'"{manufacturer} {model}"'
    market_suffix = f" {market}" if market else ""
    queries: list[str] = []

    for domain in official_domains:
        queries.append(
            f"site:{domain} {entity} brochure OR catalogo OR scheda tecnica OR manual"
        )

    for template in search_terms.baseline_queries:
        queries.append(
            _format_query_template(
                template,
                manufacturer=manufacturer,
                model=model,
                market=market,
            )
        )

    if extra_terms:
        extra_chunk = " ".join(f'"{term}"' for term in extra_terms[:4])
        queries.append(f"{entity}{market_suffix} {extra_chunk}")

    for group in search_terms.query_groups:
        if not group.terms:
            continue
        term_chunk = " ".join(f'"{term}"' for term in group.terms[:4])
        queries.append(f"{entity}{market_suffix} {term_chunk}")

    return unique_preserve_order(queries)[:max_queries]


def build_legacy_field_queries(
    *,
    manufacturer: str,
    model: str,
    market: str | None,
    official_domains: list[str],
    max_queries: int,
    fields: list[str],
) -> list[str]:
    """Backward-compatible query builder using raw field path names."""
    entity = f'"{manufacturer} {model}"'
    market_suffix = f" {market}" if market else ""
    field_groups = [fields[index : index + 4] for index in range(0, len(fields), 4)]

    queries = [
        f"{entity}{market_suffix} technical specifications",
        f"{entity}{market_suffix} brochure filetype:pdf",
        f"{entity}{market_suffix} operator manual filetype:pdf",
        f"{entity}{market_suffix} technical data dimensions weight engine transmission hydraulics",
        f"{entity}{market_suffix} homologation type approval specifications",
        f'{entity} "technische daten" OR "fiche technique" OR "dati tecnici"',
    ]

    for group in field_groups:
        queries.append(
            f"{entity}{market_suffix} " + " ".join(f'"{field}"' for field in group)
        )

    for domain in official_domains:
        queries.insert(0, f"site:{domain} {entity} brochure OR manual OR specifications")

    return unique_preserve_order(queries)[:max_queries]
