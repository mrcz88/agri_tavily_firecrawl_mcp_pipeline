# Pipeline MCP Tavily + Firecrawl → OpenAI → Scheda Tecnica

Pipeline agentica che usa OpenAI Responses API con server MCP remoti Tavily e Firecrawl per raccogliere evidenze dal web e produrre una `SchedaTecnicaEnvelope` conforme a `schemas/scheda-tecnica-v1.json`.

Documentazione architetturale: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
Esempi di esecuzione: [docs/examples.md](docs/examples.md).

## Installazione

```bash
python -m venv .venv
.venv\Scripts\activate   # Windows
pip install -r requirements.txt
cp .env.example .env
```

Inserisci in `.env` le chiavi `TAVILY_API_KEY`, `FIRECRAWL_API_KEY`, `OPENAI_API_KEY`.

## Esecuzione

```bash
python run_research.py \
  --manufacturer VBC \
  --model "C2/C" \
  --market Italy \
  --profile cimatrice \
  --official-domain vbcitalia.com \
  --max-turns 6 \
  --output results/vbc_c2c.json
```

## Output

Per ogni run in `artifacts/<run_id>/`:

- `config.json` — target e path richiesti
- `turns.jsonl` — log per turno (campi mancanti, query, chiamate MCP)
- `sources/` — markdown e metadati delle fonti scaricate
- `field_extractions.json` — estrazione strutturata finale
- `envelope.json` — `SchedaTecnicaEnvelope` con `field_meta` e `unresolved_paths`

Il file indicato con `--output` contiene la stessa envelope.

## Tuning

| Variabile | Default | Descrizione |
|-----------|---------|-------------|
| `MAX_TURNS` | 6 | Turni di ricerca MCP |
| `MAX_TAVILY_CALLS` | 20 | Budget chiamate Tavily |
| `MAX_FIRECRAWL_CALLS` | 15 | Budget chiamate Firecrawl |
| `OPENAI_MODEL` | gpt-5.6 | Modello OpenAI |

Per un test economico: `--max-turns 2 --max-tavily-calls 6 --max-firecrawl-calls 4`.
