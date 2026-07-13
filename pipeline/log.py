"""Stdout progress logging for the research pipeline."""

from __future__ import annotations

import json
import sys
from datetime import datetime


def _now() -> str:
    return datetime.now().strftime("%H:%M:%S")


def log(message: str) -> None:
    print(f"[{_now()}] {message}", flush=True)


def log_section(title: str) -> None:
    log(f"--- {title} ---")


def log_mcp_call(server_label: str, tool_name: str, arguments: str) -> None:
    detail = _format_mcp_arguments(server_label, tool_name, arguments)
    log(f"  → {detail}")


def _format_mcp_arguments(server_label: str, tool_name: str, arguments: str) -> str:
    try:
        args = json.loads(arguments) if arguments else {}
    except json.JSONDecodeError:
        return f"{server_label}.{tool_name}: {arguments[:180]}"

    if not isinstance(args, dict):
        return f"{server_label}.{tool_name}: {str(args)[:180]}"

    if server_label == "tavily":
        query = (
            args.get("query")
            or args.get("q")
            or args.get("search_query")
            or args.get("input")
        )
        if query:
            return f"tavily search: {query}"

    if server_label == "firecrawl":
        url = args.get("url")
        if isinstance(url, str):
            return f"firecrawl scrape: {url}"
        urls = args.get("urls")
        if isinstance(urls, list) and urls:
            return f"firecrawl scrape: {urls[0]}"

    compact = json.dumps(args, ensure_ascii=False)
    if len(compact) > 180:
        compact = compact[:177] + "..."
    return f"{server_label}.{tool_name}: {compact}"


def log_waiting(message: str) -> None:
    log(f"  … {message}")


def log_to_stderr(message: str) -> None:
    print(f"[{_now()}] {message}", file=sys.stderr, flush=True)
