"""Pydantic models for SchedaTecnica v1 and related envelopes."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class NumericRange(StrictModel):
    min: float | None = None
    max: float | None = None
    note: str | None = None


class PressioneBar(StrictModel):
    min: float | None = None
    max: float | None = None


class Potenza(StrictModel):
    cv: float | None = None
    kw: float | None = None


class PresenzaMercatoItaliano(StrictModel):
    disponibile: bool | None = None
    evidenze: list[str] = Field(default_factory=list)
    note: str | None = None


class BarraTaglio(StrictModel):
    lunghezza_utile_mm: int = Field(ge=1)
    coltelli_per_barra: int | None = Field(default=None, ge=1)


class GruppoBarre(StrictModel):
    numero_barre: int | None = Field(default=None, ge=0)
    varianti: list[BarraTaglio] = Field(default_factory=list)


class OrganiTaglio(StrictModel):
    verticali: GruppoBarre | None = None
    superiori: GruppoBarre | None = None


class Idraulica(StrictModel):
    portata_l_min: NumericRange | None = None
    pressione_bar: PressioneBar | None = None
    circuiti_richiesti: str | None = None


class SchedaTecnicaV1(StrictModel):
    schema_version: Literal["scheda-tecnica-v1"] = "scheda-tecnica-v1"

    marca: str | None = None
    modello: str | None = None
    configurazione: str | None = None

    presenza_mercato_italiano: PresenzaMercatoItaliano | None = None

    montaggio: str | None = None
    schema_lavoro: str | None = None
    sistema_taglio: str | None = None
    copertura_filari: str | None = None

    organi_taglio: OrganiTaglio | None = None

    larghezza_lavoro_m: NumericRange | None = None

    regolazioni: list[str] = Field(default_factory=list)
    movimenti_disponibili: list[str] = Field(default_factory=list)
    distributori_necessari: list[str] = Field(default_factory=list)
    connessioni_idrauliche_aggiuntive: list[str] = Field(default_factory=list)

    alimentazione: str | None = None
    comando: str | None = None
    idraulica: Idraulica | None = None

    velocita_massima_km_h: float | None = None
    potenza_trattore_min: Potenza | None = None
    peso_kg: NumericRange | None = None

    sicurezza: list[str] = Field(default_factory=list)
    opzioni_note: list[str] = Field(default_factory=list)

    fonte_primaria: str | None = None


class Evidence(StrictModel):
    url: str
    source_title: str | None = None
    source_type: str | None = None
    page: int | None = None
    quote: str


class FieldMeta(StrictModel):
    status: Literal["verified", "single_source", "conflict", "missing"]
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: list[Evidence] = Field(default_factory=list)
    normalized: bool = False
    review_required: bool = False
    notes: list[str] = Field(default_factory=list)


class TargetProduct(StrictModel):
    manufacturer: str
    model: str
    market: str | None = None
    official_domains: list[str] = Field(default_factory=list)


class SchedaTecnicaEnvelope(StrictModel):
    schema_version: Literal["scheda-tecnica-envelope-v1"] = (
        "scheda-tecnica-envelope-v1"
    )
    run_id: str
    generated_at: datetime
    target: TargetProduct
    scheda: SchedaTecnicaV1
    field_meta: dict[str, FieldMeta] = Field(default_factory=dict)
    unresolved_paths: list[str] = Field(default_factory=list)
    validation_messages: list[str] = Field(default_factory=list)


KW_PER_CV = 0.735499
CV_PER_KW = 1.35962


def round_power(value: float) -> float:
    return round(value, 1)


def complete_potenza(potenza: Potenza | None) -> Potenza | None:
    if potenza is None:
        return None
    cv = potenza.cv
    kw = potenza.kw
    if cv is not None and kw is None:
        kw = round_power(cv * KW_PER_CV)
    elif kw is not None and cv is None:
        cv = round_power(kw * CV_PER_KW)
    if cv is None and kw is None:
        return None
    return Potenza(cv=cv, kw=kw)
