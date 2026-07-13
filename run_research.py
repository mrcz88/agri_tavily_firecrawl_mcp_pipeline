#!/usr/bin/env python3
"""CLI entry point for MCP agent research pipeline."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from pipeline.runner import run_pipeline
from pipeline.settings import load_settings


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Research agricultural machine specs via Tavily/Firecrawl MCP."
    )
    parser.add_argument("--manufacturer", required=True, help="Manufacturer name")
    parser.add_argument("--model", required=True, help="Model name")
    parser.add_argument("--market", default="Italy", help="Market suffix for queries")
    parser.add_argument("--profile", default="cimatrice", help="Product profile name")
    parser.add_argument(
        "--official-domain",
        action="append",
        default=[],
        dest="official_domains",
        help="Official domain(s), repeatable",
    )
    parser.add_argument("--max-turns", type=int, help="Max research turns")
    parser.add_argument("--max-tavily-calls", type=int, help="Max Tavily MCP calls")
    parser.add_argument(
        "--max-firecrawl-calls",
        type=int,
        help="Max Firecrawl MCP calls",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output envelope JSON path",
    )
    return parser


async def _main_async(args: argparse.Namespace) -> int:
    settings = load_settings(
        max_turns=args.max_turns,
        max_tavily_calls=args.max_tavily_calls,
        max_firecrawl_calls=args.max_firecrawl_calls,
    )
    output = args.output or Path("results") / f"{args.manufacturer}_{args.model}.json".replace(
        "/", "_"
    ).replace(" ", "_")

    print(
        f"Avvio ricerca: {args.manufacturer} {args.model} "
        f"(profilo {args.profile}, mercato {args.market})",
        flush=True,
    )

    result = await run_pipeline(
        manufacturer=args.manufacturer,
        model=args.model,
        market=args.market,
        profile_name=args.profile,
        official_domains=args.official_domains,
        settings=settings,
        output_path=output,
    )

    envelope = result.envelope
    print("\n--- Riepilogo ---", flush=True)
    print(f"Run ID: {result.state.run_id}", flush=True)
    print(f"Sources: {len(result.state.sources)}", flush=True)
    print(f"Tavily calls: {result.state.tavily_calls}", flush=True)
    print(f"Firecrawl calls: {result.state.firecrawl_calls}", flush=True)
    print(f"Unresolved paths: {len(envelope.unresolved_paths)}", flush=True)
    print(f"Envelope: {result.envelope_path}", flush=True)
    print(f"Output: {output}", flush=True)

    if envelope.validation_messages:
        print("Validation messages:")
        for message in envelope.validation_messages[:10]:
            print(f"  - {message}")

    summary = {
        "run_id": result.state.run_id,
        "manufacturer": args.manufacturer,
        "model": args.model,
        "sources": len(result.state.sources),
        "unresolved_paths": envelope.unresolved_paths,
        "output": str(output),
        "artifacts_dir": str(result.artifacts_dir),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        raise SystemExit(asyncio.run(_main_async(args)))
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        raise SystemExit(130) from None
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
