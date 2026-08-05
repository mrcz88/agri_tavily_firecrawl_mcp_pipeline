# Esempi

## Cimatrice VBC C2/C (mercato Italia)

```bash
python run_research.py \
  --manufacturer VBC --model "C2/C" \
  --market Italy --profile cimatrice \
  --official-domain vbcitalia.com \
  --max-turns 6
```

Senza `-o`, l’envelope viene scritto in `results/VBC_C2_C.json` e in `artifacts/<run_id>/envelope.json`.

Per salvare in un path esplicito:

```bash
python run_research.py \
  --manufacturer VBC --model "C2/C" \
  --market Italy --profile cimatrice \
  --official-domain vbcitalia.com \
  --max-turns 6 \
  -o results/vbc_c2c.json
```

Per un test più economico (meno turni e meno chiamate MCP):

```bash
python run_research.py \
  --manufacturer VBC --model "C2/C" \
  --market Italy --profile cimatrice \
  --official-domain vbcitalia.com \
  --max-turns 2 \
  --max-tavily-calls 6 \
  --max-firecrawl-calls 4 \
  -o results/vbc_c2c_smoke.json
```
