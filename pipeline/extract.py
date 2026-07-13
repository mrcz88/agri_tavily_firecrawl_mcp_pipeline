"""Final structured field extraction from collected sources."""

from __future__ import annotations

from typing import Any, Literal

from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field

from models.scheda_tecnica import Evidence
from pipeline.settings import Settings
from pipeline.state import ResearchState


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FieldExtraction(StrictModel):
    path: str
    value_text: str | None = None
    numeric_value: float | None = None
    status: Literal["verified", "single_source", "conflict", "missing"] = "missing"
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    evidence: list[Evidence] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class ExtractionResult(StrictModel):
    fields: list[FieldExtraction]
    summary: str | None = None


EXTRACTION_SYSTEM = """Sei un estrattore tecnico per schede macchine agricole.

Compito: estrarre valori per ogni schema path richiesto SOLO dalle fonti fornite.
- Se non c'è evidenza esplicita, status=missing e value_text=null.
- verified: stesso valore da 2+ fonti indipendenti con citazioni.
- single_source: una sola fonte affidabile (preferire sito ufficiale o PDF tecnico).
- conflict: fonti discordanti; riporta la migliore in value_text e spiega in notes.
- Ogni campo non-missing deve avere almeno una evidence con url e quote (max 400 caratteri).
- Per campi vocabolario controllato, usa il codice o l'etichetta trovata nel testo (la normalizzazione avviene dopo).
- Per liste (regolazioni, sicurezza, ecc.) usa JSON array in value_text, es. ["voce1","voce2"].
- Per lunghezze barre multiple usa JSON array di numeri in value_text per organi_taglio.*.lunghezze_utili_mm.
"""


def _build_extraction_prompt(state: ResearchState, settings: Settings) -> str:
    paths = "\n".join(f"- {path}" for path in state.requested_paths)
    sources = state.sources_context(settings.max_source_chars)
    return f"""# Estrazione scheda tecnica

Prodotto: "{state.manufacturer} {state.model}"
Mercato: {state.market or "non specificato"}

## Path da valorizzare
{paths}

## Fonti raccolte
{sources if sources else "(nessuna fonte scaricata)"}
"""


async def extract_fields(
    client: AsyncOpenAI,
    settings: Settings,
    state: ResearchState,
) -> ExtractionResult:
    response = await client.responses.parse(
        model=settings.openai_model,
        instructions=EXTRACTION_SYSTEM,
        input=_build_extraction_prompt(state, settings),
        text_format=ExtractionResult,
        timeout=settings.request_timeout_seconds,
    )
    parsed = response.output_parsed
    if parsed is None:
        return ExtractionResult(fields=[])
    return parsed
