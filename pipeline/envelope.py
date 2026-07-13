"""Build SchedaTecnicaEnvelope from structured field extractions."""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any

from models.scheda_tecnica import (
    BarraTaglio,
    Evidence,
    FieldMeta,
    GruppoBarre,
    Idraulica,
    NumericRange,
    OrganiTaglio,
    Potenza,
    PresenzaMercatoItaliano,
    PressioneBar,
    SchedaTecnicaEnvelope,
    SchedaTecnicaV1,
    TargetProduct,
    complete_potenza,
)
from models.vocabulary import (
    load_all_vocabularies,
    normalize_list,
    split_list_text,
)
from pipeline.extract import ExtractionResult, FieldExtraction
from pipeline.state import ResearchState, utc_now

REVIEW_STATUSES = {"single_source", "conflict", "missing"}


def _parse_json_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("["):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    return parsed
            except json.JSONDecodeError:
                pass
        return split_list_text(text)
    return [value]


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        match = re.search(r"-?\d+(?:[.,]\d+)?", value.replace(",", "."))
        if match:
            return float(match.group(0))
    return None


def _to_int(value: Any) -> int | None:
    number = _to_float(value)
    if number is None:
        return None
    return int(round(number))


def extractions_to_specs(extractions: list[FieldExtraction]) -> dict[str, dict[str, Any]]:
    specs: dict[str, dict[str, Any]] = {}
    for item in extractions:
        specs[item.path] = {
            "field_name": item.path,
            "value_text": item.value_text,
            "numeric_value": item.numeric_value,
            "status": item.status,
            "confidence": item.confidence,
            "evidence": [ev.model_dump() for ev in item.evidence],
            "notes": item.notes,
        }
    return specs


def _is_missing(spec: dict[str, Any] | None) -> bool:
    if spec is None:
        return True
    return spec.get("status") == "missing"


def _field_meta_from_spec(spec: dict[str, Any] | None) -> FieldMeta:
    if spec is None or _is_missing(spec):
        return FieldMeta(status="missing", confidence=0.0)

    evidence = [
        Evidence(
            url=item["url"],
            source_title=item.get("source_title"),
            source_type=item.get("source_type"),
            page=item.get("page"),
            quote=item.get("quote", "")[:800],
        )
        for item in spec.get("evidence", [])
    ]
    status = spec.get("status", "missing")
    confidence = float(spec.get("confidence", 0.0))
    return FieldMeta(
        status=status,
        confidence=confidence,
        evidence=evidence,
        review_required=status in REVIEW_STATUSES or confidence < 0.75,
        notes=list(spec.get("notes", [])),
    )


def _build_varianti(
    lunghezze: list[Any],
    coltelli: list[Any],
) -> list[BarraTaglio]:
    varianti: list[BarraTaglio] = []
    for index, raw_length in enumerate(lunghezze):
        length = _to_int(raw_length)
        if length is None:
            continue
        knives = _to_int(coltelli[index]) if index < len(coltelli) else None
        varianti.append(
            BarraTaglio(lunghezza_utile_mm=length, coltelli_per_barra=knives)
        )
    return varianti


def _build_gruppo_barre(
    specs: dict[str, dict[str, Any]],
    prefix: str,
) -> GruppoBarre | None:
    numero = specs.get(f"{prefix}.numero_barre")
    lunghezze = specs.get(f"{prefix}.lunghezze_utili_mm")
    coltelli = specs.get(f"{prefix}.coltelli_per_barra")

    if all(_is_missing(spec) for spec in (numero, lunghezze, coltelli)):
        return None

    numero_barre = None
    if not _is_missing(numero):
        numero_barre = _to_int(numero.get("numeric_value")) or _to_int(
            numero.get("value_text")
        )

    lunghezze_values: list[Any] = []
    if not _is_missing(lunghezze):
        lunghezze_values = _parse_json_list(lunghezze.get("value_text"))
        if not lunghezze_values and lunghezze.get("numeric_value") is not None:
            lunghezze_values = [lunghezze["numeric_value"]]

    coltelli_values: list[Any] = []
    if not _is_missing(coltelli):
        coltelli_values = _parse_json_list(coltelli.get("value_text"))

    varianti = _build_varianti(lunghezze_values, coltelli_values)
    if numero_barre is None and not varianti:
        return None

    return GruppoBarre(numero_barre=numero_barre, varianti=varianti)


def _build_numeric_range(
    min_spec: dict[str, Any] | None,
    max_spec: dict[str, Any] | None,
    note_spec: dict[str, Any] | None,
) -> NumericRange | None:
    if all(_is_missing(spec) for spec in (min_spec, max_spec, note_spec)):
        return None

    min_value = None
    max_value = None
    if not _is_missing(min_spec):
        min_value = min_spec.get("numeric_value")
        if min_value is None:
            min_value = _to_float(min_spec.get("value_text"))

    if not _is_missing(max_spec):
        max_value = max_spec.get("numeric_value")
        if max_value is None:
            max_value = _to_float(max_spec.get("value_text"))

    note = None
    if not _is_missing(note_spec):
        note = note_spec.get("value_text")

    if min_value is None and max_value is None and not note:
        return None

    return NumericRange(min=min_value, max=max_value, note=note)


def _parse_pressione(spec: dict[str, Any] | None) -> PressioneBar | None:
    if _is_missing(spec):
        return None

    numeric = spec.get("numeric_value")
    if numeric is not None:
        return PressioneBar(min=float(numeric), max=float(numeric))

    text = (spec.get("value_text") or "").strip()
    if not text:
        return None

    numbers = [
        float(match.replace(",", "."))
        for match in re.findall(r"\d+(?:[.,]\d+)?", text)
    ]
    if not numbers:
        return None
    if len(numbers) == 1:
        return PressioneBar(min=numbers[0], max=numbers[0])
    return PressioneBar(min=numbers[0], max=numbers[-1])


def _parse_presenza_mercato(
    spec: dict[str, Any] | None,
    vocabularies: dict[str, Any],
) -> PresenzaMercatoItaliano | None:
    if _is_missing(spec):
        return None

    text = (spec.get("value_text") or "").lower()
    disponibile: bool | None = None
    if re.search(r"\b(s[iì]|presente|disponibile)\b", text):
        disponibile = True
    elif re.search(r"\b(no|assente|non disponibile)\b", text):
        disponibile = False

    evidenze_vocab = vocabularies["presenza_mercato_evidenze"]
    evidenze: list[str] = []
    lookup = evidenze_vocab.lookup
    for key, codice in sorted(lookup.items(), key=lambda item: -len(item[0])):
        if key and key in text and codice not in evidenze:
            evidenze.append(codice)
    if not evidenze and disponibile is True:
        evidenze = ["pagina_prodotto_italiana"]

    notes = list(spec.get("notes", []))
    note = notes[0] if notes else None

    return PresenzaMercatoItaliano(
        disponibile=disponibile,
        evidenze=evidenze,
        note=note,
    )


def build_envelope(
    state: ResearchState,
    extraction: ExtractionResult,
    *,
    min_confidence: float = 0.75,
    vocabularies: dict[str, Any] | None = None,
) -> SchedaTecnicaEnvelope:
    vocabularies = vocabularies or load_all_vocabularies()
    specs = extractions_to_specs(extraction.fields)

    target = TargetProduct(
        manufacturer=state.manufacturer,
        model=state.model,
        market=state.market,
        official_domains=list(state.official_domains),
    )

    field_meta: dict[str, FieldMeta] = {}
    validation_messages: list[str] = []
    unresolved_paths: list[str] = []

    def meta_for(path: str, spec: dict[str, Any] | None) -> FieldMeta:
        meta = _field_meta_from_spec(spec)
        if meta.confidence < min_confidence and meta.status != "missing":
            meta.review_required = True
        field_meta[path] = meta
        if meta.status in REVIEW_STATUSES:
            unresolved_paths.append(path)
        return meta

    def text_value(path: str) -> str | None:
        spec = specs.get(path)
        meta_for(path, spec)
        if _is_missing(spec):
            return None
        return spec.get("value_text")

    def normalize_single(path: str, vocab_key: str) -> str | None:
        spec = specs.get(path)
        meta = meta_for(path, spec)
        if _is_missing(spec):
            return None
        raw = spec.get("value_text")
        if not raw:
            return None
        codice, non_standard = vocabularies[vocab_key].normalize(raw)
        meta.normalized = not non_standard
        if non_standard:
            meta.review_required = True
            validation_messages.append(
                f"{path}: valore non mappato nel vocabolario ({raw!r})"
            )
        return codice

    def normalize_multi(path: str, vocab_key: str) -> list[str]:
        spec = specs.get(path)
        meta = meta_for(path, spec)
        if _is_missing(spec):
            return []
        raw_values = _parse_json_list(spec.get("value_text"))
        if not raw_values:
            raw_values = split_list_text(spec.get("value_text") or "")
        codici, non_standard = normalize_list(
            [str(item) for item in raw_values],
            vocabularies[vocab_key],
        )
        meta.normalized = not non_standard
        if non_standard:
            meta.review_required = True
            validation_messages.append(
                f"{path}: uno o più valori non mappati nel vocabolario"
            )
        return codici

    verticali = _build_gruppo_barre(specs, "organi_taglio.verticali")
    superiori = _build_gruppo_barre(specs, "organi_taglio.superiori")
    organi_taglio = None
    if verticali is not None or superiori is not None:
        organi_taglio = OrganiTaglio(verticali=verticali, superiori=superiori)
        for suffix, gruppo in (("verticali", verticali), ("superiori", superiori)):
            if gruppo is None:
                continue
            base = f"organi_taglio.{suffix}"
            meta_for(f"{base}.numero_barre", specs.get(f"{base}.numero_barre"))
            meta_for(f"{base}.varianti", specs.get(f"{base}.lunghezze_utili_mm"))

    larghezza = _build_numeric_range(
        specs.get("larghezza_lavoro_m.min"),
        specs.get("larghezza_lavoro_m.max"),
        specs.get("larghezza_lavoro_m.note"),
    )
    if larghezza is not None:
        for suffix in ("min", "max", "note"):
            meta_for(f"larghezza_lavoro_m.{suffix}", specs.get(f"larghezza_lavoro_m.{suffix}"))

    peso = _build_numeric_range(
        specs.get("peso_kg.min"),
        specs.get("peso_kg.max"),
        specs.get("peso_kg.note"),
    )
    if peso is not None:
        for suffix in ("min", "max", "note"):
            meta_for(f"peso_kg.{suffix}", specs.get(f"peso_kg.{suffix}"))

    cv_spec = specs.get("potenza_trattore_min.cv")
    kw_spec = specs.get("potenza_trattore_min.kw")
    meta_for("potenza_trattore_min.cv", cv_spec)
    meta_for("potenza_trattore_min.kw", kw_spec)
    potenza = complete_potenza(
        Potenza(
            cv=_to_float(cv_spec.get("numeric_value"))
            if cv_spec and not _is_missing(cv_spec)
            else None,
            kw=_to_float(kw_spec.get("numeric_value"))
            if kw_spec and not _is_missing(kw_spec)
            else None,
        )
    )

    portata = _build_numeric_range(
        specs.get("idraulica.portata_l_min.min"),
        specs.get("idraulica.portata_l_min.max"),
        None,
    )
    pressione_spec = specs.get("idraulica.pressione_bar")
    pressione = _parse_pressione(pressione_spec)
    circuiti = text_value("idraulica.circuiti_richiesti")
    idraulica = None
    if portata is not None or pressione is not None or circuiti:
        idraulica = Idraulica(
            portata_l_min=portata,
            pressione_bar=pressione,
            circuiti_richiesti=circuiti,
        )
    for path in (
        "idraulica.portata_l_min.min",
        "idraulica.portata_l_min.max",
        "idraulica.pressione_bar",
        "idraulica.circuiti_richiesti",
    ):
        meta_for(path, specs.get(path))

    velocita_spec = specs.get("velocita_massima_km_h")
    meta_for("velocita_massima_km_h", velocita_spec)
    velocita = None
    if not _is_missing(velocita_spec):
        velocita = velocita_spec.get("numeric_value")
        if velocita is None:
            velocita = _to_float(velocita_spec.get("value_text"))

    scheda = SchedaTecnicaV1(
        marca=text_value("marca"),
        modello=text_value("modello"),
        configurazione=text_value("configurazione"),
        presenza_mercato_italiano=_parse_presenza_mercato(
            specs.get("presenza_mercato_italiano"),
            vocabularies,
        ),
        montaggio=normalize_single("montaggio", "montaggio"),
        schema_lavoro=text_value("schema_lavoro"),
        sistema_taglio=text_value("sistema_taglio"),
        copertura_filari=normalize_single("copertura_filari", "copertura_filari"),
        organi_taglio=organi_taglio,
        larghezza_lavoro_m=larghezza,
        regolazioni=normalize_multi("regolazioni", "regolazioni"),
        movimenti_disponibili=normalize_multi(
            "movimenti_disponibili", "movimenti_disponibili"
        ),
        distributori_necessari=normalize_multi(
            "distributori_necessari", "distributori_necessari"
        ),
        connessioni_idrauliche_aggiuntive=normalize_multi(
            "connessioni_idrauliche_aggiuntive",
            "connessioni_idrauliche_aggiuntive",
        ),
        alimentazione=normalize_single("alimentazione", "alimentazione"),
        comando=normalize_single("comando", "comando"),
        idraulica=idraulica,
        velocita_massima_km_h=velocita,
        potenza_trattore_min=potenza,
        peso_kg=peso,
        sicurezza=normalize_multi("sicurezza", "sicurezza"),
        opzioni_note=(
            [
                note.strip()
                for note in split_list_text(
                    (specs.get("opzioni_note") or {}).get("value_text") or ""
                )
            ]
            if not _is_missing(specs.get("opzioni_note"))
            else []
        ),
        fonte_primaria=text_value("fonte_primaria"),
    )

    meta_for("opzioni_note", specs.get("opzioni_note"))
    for path in (
        "marca",
        "modello",
        "configurazione",
        "presenza_mercato_italiano",
        "schema_lavoro",
        "sistema_taglio",
        "fonte_primaria",
    ):
        if path not in field_meta:
            meta_for(path, specs.get(path))

    for path in state.requested_paths:
        if path not in field_meta:
            meta_for(path, specs.get(path))

    unresolved_paths = sorted(set(unresolved_paths))

    return SchedaTecnicaEnvelope(
        run_id=state.run_id,
        generated_at=utc_now(),
        target=target,
        scheda=scheda,
        field_meta=field_meta,
        unresolved_paths=unresolved_paths,
        validation_messages=validation_messages,
    )
