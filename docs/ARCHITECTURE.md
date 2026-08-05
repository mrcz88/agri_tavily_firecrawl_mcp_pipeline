# Architettura — Pipeline MCP Scheda Tecnica

Documentazione di quanto realizzato: ricerca web agentica via MCP (Tavily + Firecrawl) e OpenAI, con output normalizzato in `SchedaTecnicaEnvelope`.

Il [README](../README.md) (nella root del repo) copre installazione ed esecuzione rapida; questo documento descrive architettura, componenti e contratti dati.

---

## Obiettivo

Produrre una **scheda tecnica normalizzata** per cimatrici / prepotatrici (e macchine affini per vigneto), a partire da:

- marca e modello target;
- profilo di prodotto (`profiles/*.yaml`);
- termini di ricerca e gruppi tematici (`schemas/search-terms/`);
- vocabolari controllati (`schemas/vocabularies/`).

L’agente **non** usa query web fisse oltre il turno iniziale: dopo le baseline, inventa le ricerche successive in base ai campi ancora mancanti, usando Tavily (search) e Firecrawl (scrape/PDF) tramite MCP remoti.

---

## Vista d’insieme

```mermaid
flowchart TD
    cli[run_research.py] --> runner[pipeline/runner.py]
    runner --> profile[profiles/*.yaml]
    runner --> terms[schemas/search-terms/*.yaml]
    runner --> vocab[schemas/vocabularies/*.json]

    runner --> loop[Loop multi-turno]
    loop --> prompts[prompts.py]
    prompts --> agent[mcp_agent.py]
    agent --> openai[OpenAI Responses API]
    openai --> tavily[MCP Tavily]
    openai --> firecrawl[MCP Firecrawl]
    agent --> state[ResearchState]
    state --> gap[gap.py]

    gap -->|campi mancanti e budget OK| loop
    gap -->|stop| extract[extract.py]
    extract --> envelope[envelope.py]
    envelope --> models[models/scheda_tecnica.py]
    envelope --> out[envelope.json + results/]
    runner --> artifacts[artifacts/run_id/]
```

### Principio di design

| Responsabilità | Chi |
|----------------|-----|
| Orchestrazione, budget, stop condition | Python (`runner`, `gap`) |
| Formulazione query e chiamata tool MCP | Modello OpenAI |
| Search web | Tavily MCP remoto |
| Scrape pagine/PDF → markdown | Firecrawl MCP remoto |
| Estrazione strutturata finale | OpenAI Structured Outputs (`extract.py`) |
| Normalizzazione vocabolari + envelope | Python (`envelope.py`, `vocabulary.py`) |

I turni sono **orchestrati da Python**, non una sola conversazione libera senza limiti: ogni turno riceve stato, campi mancanti e budget residuo.

---

## Flusso runtime

1. **Bootstrap** — carica settings (env), profilo, search-terms, crea `ResearchState` e `artifacts/<run_id>/config.json`.
2. **Turno 0 (baseline)** — esegue le `baseline_queries` da search-terms (entity = `"Marca Modello"`, market suffix, eventuali `site:` su domini ufficiali).
3. **Turni 1..N (follow-up)** — `gap.py` calcola i path senza evidenza, li raggruppa con `query_groups` e passa hint/`extract_hint` al modello; l’agente inventa query Tavily e scrape Firecrawl.
4. **Stop** quando:
   - `MAX_TURNS` raggiunto, oppure
   - budget Tavily/Firecrawl esaurito, oppure
   - campi mancanti sotto `MIN_MISSING_TO_CONTINUE`.
5. **Estrazione finale** — `responses.parse` senza MCP, solo sulle fonti in `ResearchState`, output `FieldExtraction[]`.
6. **Envelope** — mapping a `SchedaTecnicaV1` + `field_meta` + normalizzazione vocabolari → scrittura `envelope.json` e file `--output`.

Durante i turni, lo **streaming** delle Responses API logga su stdout query/scrape in corso (turno, tool, URL).

---

## Struttura del repository

```
run_research.py              # CLI
pipeline/
  runner.py                  # Orchestratore
  settings.py                # Env, budget, URL MCP
  state.py                   # ResearchState, fonti, turn log
  gap.py                     # Campi mancanti e priorità
  prompts.py                 # System/turn prompt (+ tabelle vocabolari)
  mcp_agent.py               # Turno OpenAI + MCP (stream)
  extract.py                 # Estrazione strutturata finale
  envelope.py                # FieldExtraction → SchedaTecnicaEnvelope
  artifacts.py               # Persistenza run
  log.py                     # Progress su stdout
models/
  scheda_tecnica.py          # Pydantic: scheda + envelope (fonte operativa)
  profile.py                 # Profilo YAML
  search_terms.py            # Loader search-terms
  vocabulary.py              # Vocabolari controllati
profiles/
  cimatrice.yaml             # Path richiesti, ref search-terms, vocabulary_dir
schemas/
  search-terms/cimatrice.yaml
  vocabularies/*.json
  scheda-tecnica-v1.json     # Contratto documentale (non letto a runtime)
artifacts/<run_id>/          # Trace per run
results/                     # Envelope di output
```

---

## Componenti pipeline

### `run_research.py`

Entry point CLI. Parametri principali:

| Flag | Ruolo |
|------|--------|
| `--manufacturer` / `--model` | Target prodotto |
| `--market` | Suffisso mercato nelle query (default `Italy`) |
| `--profile` | Profilo in `profiles/` (default `cimatrice`) |
| `--official-domain` | Domini ufficiali (ripetibile) |
| `--max-turns` / `--max-tavily-calls` / `--max-firecrawl-calls` | Budget |
| `-o` / `--output` | Path envelope JSON |

### `pipeline/runner.py`

Coordina il ciclo: profilo → baseline → loop MCP → extract → envelope → artifacts.

### `pipeline/mcp_agent.py`

- Configura tool MCP remoti:
  - Tavily: `https://mcp.tavily.com/mcp/?tavilyApiKey=...`
  - Firecrawl: `https://mcp.firecrawl.dev/v2/mcp` + header `Authorization: Bearer ...`
- `require_approval: never` per automazione.
- Preferisce `responses.create(stream=True)` per log live; fallback non-stream se necessario.
- Ingestisce output Firecrawl come `SourceDocument` in `ResearchState`.
- Parsa il blocco JSON `turn_summary` (query eseguite, path con evidenza).

### `pipeline/gap.py`

- `missing_paths` = path richiesti senza evidenza accumulata.
- `prioritized_groups` allinea i mancanti ai `query_groups` di search-terms.
- `should_continue` applica budget e soglia campi mancanti.

### `pipeline/prompts.py`

Costruisce:

- **system prompt**: obiettivo, regole, elenco campi, `query_groups`, tabelle vocabolario;
- **turn prompt**: turno N, mancanti, fonti già scaricate, baseline o priorità follow-up.

### `pipeline/extract.py`

Structured Outputs → `ExtractionResult` / `FieldExtraction` (path, value, status, confidence, evidence).

Status ammessi: `verified` | `single_source` | `conflict` | `missing`.

### `pipeline/envelope.py`

Converte le estrazioni in `SchedaTecnicaEnvelope`:

- costruisce oggetti annidati (`OrganiTaglio`, `NumericRange`, `Idraulica`, …);
- normalizza campi controllati via `models/vocabulary.py`;
- popola `field_meta`, `unresolved_paths`, `validation_messages`.

---

## Configurazione e asset

### Profilo — `profiles/cimatrice.yaml`

| Sezione | Uso attuale |
|---------|-------------|
| `search.search_terms_ref` | Path YAML search-terms |
| `search.extra_terms` / `max_queries` | Arricchimento baseline |
| `extraction.requested_paths` | Campi da valorizzare |
| `publish_gate.min_confidence` | Soglia review su `field_meta` |
| `transform.vocabulary_dir` | Directory vocabolari |
| `search.avoid_terms` | Definito ma **non** usato dal codice attuale |
| `consolidation.system_prompt_ref` | Rimasuglio legacy, **non** letto |

### Search-terms — `schemas/search-terms/cimatrice.yaml`

| Sezione | Uso |
|---------|-----|
| `baseline_queries` | Turno 0 (template `{entity}`, `{market_suffix}`) |
| `query_groups` | Nome + termini web + `schema_ids` (path logici) |
| `fields.*.extract_hint` | Hint semantici nei turni follow-up |
| `fields.*.search_terms` | Presenti nel YAML, **non** iniettati nei prompt |

### Vocabolari — `schemas/vocabularies/`

Usati in **due punti**:

1. **Prompt** — tabelle codice / etichetta / sinonimi per guidare il modello;
2. **Post-processing** — `normalize()` deterministico; valori non mappati → `review_required` / messaggi di validazione.

Campi tipicamente controllati: `montaggio`, `copertura_filari`, `regolazioni`, `movimenti_disponibili`, `distributori_necessari`, `connessioni_idrauliche_aggiuntive`, `alimentazione`, `comando`, `sicurezza`, evidenze mercato italiano.

### JSON Schema vs Pydantic

| Asset | Ruolo |
|-------|--------|
| `schemas/scheda-tecnica-v1.json` | Contratto / documentazione (non caricato a runtime) |
| `models/scheda_tecnica.py` | **Fonte operativa** della forma dati |

Modifiche allo schema richiedono allineamento dei modelli Pydantic (e viceversa) per evitare drift.

---

## Output

### `SchedaTecnicaEnvelope`

```text
schema_version: scheda-tecnica-envelope-v1
run_id, generated_at, target
scheda: SchedaTecnicaV1          # dati normalizzati
field_meta: { path → status, confidence, evidence, … }
unresolved_paths: […]            # missing / conflict / single_source (review)
validation_messages: […]
```

### Artifact per run — `artifacts/<run_id>/`

| File | Contenuto |
|------|-----------|
| `config.json` | Target e path richiesti |
| `turns.jsonl` | Un JSON per turno (mancanti, query, contatori MCP) |
| `sources/` | Markdown + metadati fonti |
| `field_extractions.json` | Estrazione strutturata grezza |
| `envelope.json` | Envelope finale |

Il path `--output` (es. `results/…`) contiene la stessa envelope.

---

## Integrazioni esterne

```mermaid
sequenceDiagram
    participant Py as Python runner
    participant OAI as OpenAI Responses
    participant Tav as Tavily MCP
    participant FC as Firecrawl MCP

    Py->>OAI: turn N (instructions + input + tools MCP)
    OAI->>Tav: search(query)
    Tav-->>OAI: risultati URL/snippet
    OAI->>FC: scrape(url)
    FC-->>OAI: markdown
    OAI-->>Py: response + mcp_call outputs
    Note over Py: aggiorna ResearchState e gap
```

- **Nessun client HTTP custom** verso Tavily/Firecrawl: solo MCP esposti all’API OpenAI.
- Timeout tipico elevato (`REQUEST_TIMEOUT_SECONDS`, default ~600s): un turno con più scrape può richiedere diversi minuti.

---

## Ambiente e budget

| Variabile | Default | Descrizione |
|-----------|---------|-------------|
| `TAVILY_API_KEY` | — | Obbligatoria |
| `FIRECRAWL_API_KEY` | — | Obbligatoria |
| `OPENAI_API_KEY` | — | Obbligatoria |
| `OPENAI_MODEL` | `gpt-5.6` | Modello Responses |
| `MAX_TURNS` | 6 | Turni di ricerca |
| `MAX_TAVILY_CALLS` | 20 | Budget chiamate Tavily |
| `MAX_FIRECRAWL_CALLS` | 15 | Budget chiamate Firecrawl |
| `MIN_MISSING_TO_CONTINUE` | 1 | Soglia stop su campi mancanti |
| `REQUEST_TIMEOUT_SECONDS` | 600 | Timeout richiesta OpenAI |
| `ARTIFACTS_DIR` | `./artifacts` | Root artifact |

---

## Evoluzione rispetto alla pipeline precedente

La vecchia pipeline monolitica (`agri_research_pipeline.py`) chiamava Tavily/Firecrawl via REST `httpx`, con query fisse, chunking per-documento e consolidamento LLM separato.

| Prima | Ora |
|-------|-----|
| REST diretti Tavily/Firecrawl | MCP remoti via OpenAI |
| Query tutte pre-generate | Baseline + query inventate dall’agente |
| Estrazione per chunk → consolidamento | Ricerca multi-turno + estrazione finale unica |
| `transform/record_to_scheda.py` | Logica in `pipeline/envelope.py` |
| `transform/scheda_to_form.py` | Rimosso (nessun FormPayload) |
| PostgreSQL opzionale | Non presente |

---

## Estendere il sistema

1. **Nuovo profilo prodotto** — aggiungere `profiles/<nome>.yaml` + eventuale `schemas/search-terms/<nome>.yaml`.
2. **Nuovi campi scheda** — aggiornare modelli Pydantic, `requested_paths`, search-terms/`query_groups`, e (idealmente) il JSON Schema documentale.
3. **Nuovi vocabolari** — file in `schemas/vocabularies/` + mapping in `vocabulary.py` / `prompts.PATH_VOCAB_MAP` / envelope.
4. **Prompt più ricchi** — modificare `pipeline/prompts.py` e `EXTRACTION_SYSTEM` in `extract.py` (non file `.md` legacy non collegati).

---

## Limiti noti

- Un turno MCP può essere lungo e costoso; usare budget ridotti per smoke test.
- Fonti di bassa qualità o scrape falliti → molti `unresolved_paths` anche con più turni.
- Path logici in search-terms (es. `organi_taglio.verticali.lunghezze_utili_mm`) vengono mappati alla struttura `varianti[]` in envelope.
- Alcune chiavi di profilo/YAML legacy (`avoid_terms`, `fields.search_terms`, prompt consolidate) restano nel repo ma non guidano il runtime.
