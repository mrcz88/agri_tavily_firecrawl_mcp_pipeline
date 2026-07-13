"""Vocabulary loading and normalization for controlled fields."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

VOCABULARIES_DIR = Path(__file__).resolve().parent.parent / "schemas" / "vocabularies"

VOCABULARY_FILES = {
    "montaggio": "montaggio.json",
    "movimenti_disponibili": "movimenti.json",
    "regolazioni": "regolazioni.json",
    "distributori_necessari": "distributori.json",
    "connessioni_idrauliche_aggiuntive": "connessioni.json",
    "alimentazione": "alimentazione.json",
    "comando": "comando.json",
    "sicurezza": "sicurezza.json",
    "copertura_filari": "copertura_filari.json",
    "presenza_mercato_evidenze": "presenza_mercato_evidenze.json",
}


@dataclass(frozen=True)
class VoceVocabolario:
    codice: str
    etichetta: str
    sinonimi: tuple[str, ...]


@dataclass(frozen=True)
class Vocabolario:
    gruppo: str
    versione: str
    voci: tuple[VoceVocabolario, ...]
    lookup: dict[str, str]

    def normalize(self, value: str) -> tuple[str, bool]:
        """Return (codice, non_standard)."""
        key = _normalize_key(value)
        if not key:
            return value, True

        if key in self.lookup:
            codice = self.lookup[key]
            return codice, codice == "altro"

        return value, True

    def etichetta_for(self, codice: str) -> str:
        for voce in self.voci:
            if voce.codice == codice:
                return voce.etichetta
        return codice


def _normalize_key(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii")
    ascii_value = ascii_value.lower().strip()
    ascii_value = re.sub(r"[^a-z0-9]+", " ", ascii_value)
    return re.sub(r"\s+", " ", ascii_value).strip()


def _build_lookup(voci: list[dict[str, Any]]) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for voce in voci:
        codice = voce["codice"]
        keys = [voce["etichetta"], *voce.get("sinonimi", [])]
        for key in keys:
            normalized = _normalize_key(key)
            if normalized:
                lookup[normalized] = codice
        lookup[_normalize_key(codice.replace("_", " "))] = codice
    return lookup


def load_vocabolario(gruppo: str, base_dir: Path | None = None) -> Vocabolario:
    base = base_dir or VOCABULARIES_DIR
    filename = VOCABULARY_FILES[gruppo]
    payload = json.loads((base / filename).read_text(encoding="utf-8"))
    voci = tuple(
        VoceVocabolario(
            codice=item["codice"],
            etichetta=item["etichetta"],
            sinonimi=tuple(item.get("sinonimi", [])),
        )
        for item in payload["voci"]
    )
    return Vocabolario(
        gruppo=payload["gruppo"],
        versione=payload["versione"],
        voci=voci,
        lookup=_build_lookup(payload["voci"]),
    )


def load_all_vocabularies(base_dir: Path | None = None) -> dict[str, Vocabolario]:
    return {gruppo: load_vocabolario(gruppo, base_dir) for gruppo in VOCABULARY_FILES}


def split_list_text(value: str) -> list[str]:
    """Split comma/semicolon-separated free text into list items."""
    if not value or not value.strip():
        return []
    parts = re.split(r"[;\n]|,(?!\d)", value)
    return [part.strip() for part in parts if part.strip()]


def normalize_list(
    values: list[str],
    vocabolario: Vocabolario,
) -> tuple[list[str], bool]:
    """Normalize a list of values; return (codici, any_non_standard)."""
    result: list[str] = []
    any_non_standard = False
    seen: set[str] = set()

    for value in values:
        codice, non_standard = vocabolario.normalize(value)
        any_non_standard = any_non_standard or non_standard
        if codice not in seen:
            seen.add(codice)
            result.append(codice)

    return result, any_non_standard
