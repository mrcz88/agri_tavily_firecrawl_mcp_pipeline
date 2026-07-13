"""Prompt construction for MCP research agent."""

from __future__ import annotations

from models.profile import ProductProfile
from models.search_terms import SearchTermsConfig, build_search_queries
from models.vocabulary import VOCABULARY_FILES, Vocabolario, load_vocabolario
from pipeline.gap import PriorityGroup
from pipeline.settings import Budget, Settings
from pipeline.state import ResearchState

# Maps schema paths to vocabulary group keys (when controlled).
PATH_VOCAB_MAP: dict[str, str] = {
    "montaggio": "montaggio",
    "copertura_filari": "copertura_filari",
    "regolazioni": "regolazioni",
    "movimenti_disponibili": "movimenti_disponibili",
    "distributori_necessari": "distributori_necessari",
    "connessioni_idrauliche_aggiuntive": "connessioni_idrauliche_aggiuntive",
    "alimentazione": "alimentazione",
    "comando": "comando",
    "sicurezza": "sicurezza",
}


def _format_vocabulary_table(vocab: Vocabolario) -> str:
    lines = [f"### {vocab.gruppo} (v{vocab.versione})"]
    for voce in vocab.voci:
        sinonimi = ", ".join(voce.sinonimi) if voce.sinonimi else "-"
        lines.append(f"- `{voce.codice}`: {voce.etichetta} | sinonimi: {sinonimi}")
    return "\n".join(lines)


def build_vocabulary_section(
  profile: ProductProfile,
  requested_paths: list[str],
) -> str:
    vocab_dir = profile.transform.vocabulary_dir
    from pathlib import Path

    base = Path(__file__).resolve().parent.parent / vocab_dir
    groups_needed: set[str] = set()
    for path in requested_paths:
        if path in PATH_VOCAB_MAP:
            groups_needed.add(PATH_VOCAB_MAP[path])
        if path == "presenza_mercato_italiano":
            groups_needed.add("presenza_mercato_evidenze")

    sections: list[str] = []
    for gruppo in sorted(groups_needed):
        if gruppo not in VOCABULARY_FILES:
            continue
        vocab = load_vocabolario(gruppo, base)
        sections.append(_format_vocabulary_table(vocab))

    if not sections:
        return ""
    return "## Vocabolari controllati\n\n" + "\n\n".join(sections)


def build_query_groups_section(search_terms: SearchTermsConfig) -> str:
    lines = ["## Gruppi tematici (schema_id → termini web)"]
    for group in search_terms.query_groups:
        paths = ", ".join(group.schema_ids)
        terms = ", ".join(f'"{term}"' for term in group.terms)
        lines.append(f"- **{group.name}**: campi [{paths}] | termini: {terms}")
    return "\n".join(lines)


def build_system_prompt(
    profile: ProductProfile,
    search_terms: SearchTermsConfig,
) -> str:
    vocab_section = build_vocabulary_section(
        profile, profile.extraction.requested_paths
    )
    groups_section = build_query_groups_section(search_terms)

    return f"""Sei un ricercatore tecnico specializzato in macchine agricole per vigneti (cimatrici, prepotatrici).

## Obiettivo
Raccogliere evidenze dal web per compilare una scheda tecnica normalizzata (`scheda-tecnica-v1`) su un prodotto specifico.

## Strumenti MCP
- **tavily**: ricerca web. Usa query mirate in italiano/inglese/francese/tedesco.
- **firecrawl**: scraping di pagine e PDF in markdown. Preferisci fonti ufficiali del costruttore, schede tecniche, brochure, manuali.

## Regole
1. Non inventare dati: cita solo ciò che trovi nelle fonti.
2. Dopo ogni ricerca Tavily promettente, usa Firecrawl per scaricare le pagine/PDF più rilevanti.
3. Privilegia domini ufficiali del costruttore e documenti PDF tecnici.
4. Evita marketplace, social, forum generici.
5. A fine turno rispondi con un blocco JSON `turn_summary` (vedi formato sotto).

## Campi richiesti
{", ".join(profile.extraction.requested_paths)}

{groups_section}

{vocab_section}

## Formato turn_summary (obbligatorio a fine risposta)
```json
{{
  "queries_executed": ["query usata 1", "..."],
  "paths_with_evidence": ["schema.path.con.evidenza", "..."],
  "notes": "breve riepilogo di cosa hai trovato o cosa manca ancora"
}}
```

Includi in `paths_with_evidence` solo i path per cui hai trovato evidenza esplicita nelle fonti scaricate in questo turno.
"""


def build_turn_prompt(
    state: ResearchState,
    *,
    turn_index: int,
    is_baseline: bool,
    baseline_queries: list[str],
    priority_groups: list[PriorityGroup],
    budget: Budget,
    settings: Settings,
) -> str:
    remaining_tavily = budget.max_tavily_calls - state.tavily_calls
    remaining_firecrawl = budget.max_firecrawl_calls - state.firecrawl_calls
    missing = state.missing_paths()
    entity = f'"{state.manufacturer} {state.model}"'
    domains = ", ".join(state.official_domains) if state.official_domains else "nessuno"

    lines = [
        f"# Turno {turn_index}",
        f"Prodotto: {entity}",
        f"Mercato: {state.market or 'non specificato'}",
        f"Domini ufficiali: {domains}",
        "",
        f"Budget residuo: {remaining_tavily} chiamate Tavily, {remaining_firecrawl} chiamate Firecrawl.",
        f"Campi ancora senza evidenza ({len(missing)}): {', '.join(missing) if missing else 'nessuno'}",
        "",
    ]

    if state.paths_with_evidence:
        lines.append(
            "Campi con evidenza già raccolta: "
            + ", ".join(sorted(state.paths_with_evidence))
        )
        lines.append("")

    if state.sources:
        lines.append(f"Fonti già scaricate ({len(state.sources)}):")
        for url in list(state.sources.keys())[:12]:
            lines.append(f"- {url}")
        if len(state.sources) > 12:
            lines.append(f"- ... e altre {len(state.sources) - 12}")
        lines.append("")

    if is_baseline:
        lines.append("## Compito (turno iniziale)")
        lines.append(
            "Esegui le seguenti query baseline con Tavily, poi scarica con Firecrawl "
            "le migliori fonti (PDF e pagine ufficiali):"
        )
        for query in baseline_queries:
            lines.append(f"- {query}")
    else:
        lines.append("## Compito (turno successivo)")
        lines.append(
            "Inventa query Tavily mirate sui campi mancanti. "
            "Usa i gruppi tematici e gli extract_hint come guida."
        )
        for group in priority_groups:
            lines.append(f"\n### Gruppo: {group.name}")
            if group.terms:
                lines.append("Termini suggeriti: " + ", ".join(group.terms))
            for path in group.missing_paths:
                hint = group.hints.get(path, "")
                hint_text = f' — "{hint}"' if hint else ""
                lines.append(f"- `{path}`{hint_text}")

    lines.append(
        "\nAl termine, includi il blocco JSON `turn_summary` come da istruzioni di sistema."
    )
    return "\n".join(lines)


def baseline_queries_for_target(
    profile: ProductProfile,
    search_terms: SearchTermsConfig,
    *,
    manufacturer: str,
    model: str,
    market: str | None,
    official_domains: list[str],
) -> list[str]:
    domains = [domain.replace("https://", "").replace("http://", "").rstrip("/") for domain in official_domains]
    return build_search_queries(
        manufacturer=manufacturer,
        model=model,
        market=market,
        official_domains=domains,
        max_queries=profile.search.max_queries,
        search_terms=search_terms,
        extra_terms=profile.search.extra_terms or None,
    )
