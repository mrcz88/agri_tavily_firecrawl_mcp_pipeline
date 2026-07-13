"""OpenAI Responses API + MCP Tavily/Firecrawl research turns."""

from __future__ import annotations

import json
import re
from typing import Any

from openai import AsyncOpenAI

from pipeline import log as progress
from pipeline.settings import Settings
from pipeline.state import (
    ResearchState,
    TurnLog,
    TurnSummary,
    extract_markdown_from_mcp_output,
    extract_url_from_mcp_output,
)


def _parse_turn_summary(text: str) -> TurnSummary:
    if not text:
        return TurnSummary()

    fence_match = re.search(
        r"```(?:json)?\s*(\{.*?\})\s*```",
        text,
        flags=re.DOTALL,
    )
    candidates: list[str] = []
    if fence_match:
        candidates.append(fence_match.group(1))

    for match in re.finditer(
        r"\{[^{}]*\"paths_with_evidence\"[^{}]*\}", text, flags=re.DOTALL
    ):
        candidates.append(match.group(0))

    for candidate in reversed(candidates):
        try:
            payload = json.loads(candidate)
            if isinstance(payload, dict):
                return TurnSummary.model_validate(payload)
        except (json.JSONDecodeError, ValueError):
            continue

    return TurnSummary(notes=text[:2000] if text else None)


def _assistant_text_from_response(response: Any) -> str:
    chunks: list[str] = []
    for item in response.output or []:
        item_type = getattr(item, "type", None)
        if item_type == "message":
            for block in getattr(item, "content", []) or []:
                if getattr(block, "type", None) == "output_text":
                    chunks.append(getattr(block, "text", ""))
    return "\n".join(chunks).strip()


def _count_mcp_calls(response: Any) -> tuple[int, int, list[dict[str, Any]]]:
    tavily = 0
    firecrawl = 0
    calls: list[dict[str, Any]] = []

    for item in response.output or []:
        if getattr(item, "type", None) != "mcp_call":
            continue
        label = getattr(item, "server_label", "") or ""
        name = getattr(item, "name", "") or ""
        output = getattr(item, "output", None)
        arguments = getattr(item, "arguments", "") or ""
        status = getattr(item, "status", None)
        calls.append(
            {
                "server_label": label,
                "name": name,
                "arguments": arguments,
                "status": status,
                "output_preview": (output or "")[:500],
            }
        )
        if label == "tavily":
            tavily += 1
        elif label == "firecrawl":
            firecrawl += 1

    return tavily, firecrawl, calls


def _log_mcp_calls_from_response(response: Any) -> None:
    for item in response.output or []:
        if getattr(item, "type", None) != "mcp_call":
            continue
        label = getattr(item, "server_label", "") or "?"
        name = getattr(item, "name", "") or "?"
        arguments = getattr(item, "arguments", "") or ""
        status = getattr(item, "status", None)
        progress.log_mcp_call(label, name, arguments)
        if status == "failed":
            error = getattr(item, "error", None)
            if error:
                progress.log(f"  ✗ fallita: {error}")


def _ingest_mcp_outputs(
    state: ResearchState,
    response: Any,
    turn_index: int,
) -> None:
    for item in response.output or []:
        if getattr(item, "type", None) != "mcp_call":
            continue
        label = getattr(item, "server_label", "") or ""
        name = getattr(item, "name", "") or ""
        output = getattr(item, "output", None)
        arguments = getattr(item, "arguments", "") or ""
        if not output:
            continue

        url = extract_url_from_mcp_output(output) or extract_url_from_mcp_output(
            arguments
        )
        markdown = extract_markdown_from_mcp_output(output)
        if label == "firecrawl" and markdown.strip():
            if not url:
                url = f"firecrawl://turn-{turn_index}/{name}/{len(state.sources)+1}"
            state.add_source(
                url=url,
                markdown=markdown,
                turn_index=turn_index,
                server_label=label,
                tool_name=name,
            )
            progress.log(f"  ✓ fonte salvata: {url} ({len(markdown)} caratteri)")


async def _stream_research_response(
    client: AsyncOpenAI,
    kwargs: dict[str, Any],
) -> Any:
    mcp_items: dict[str, tuple[str, str]] = {}
    final_response = None

    stream = await client.responses.create(**kwargs, stream=True)
    async for event in stream:
        event_type = getattr(event, "type", None)

        if event_type == "response.output_item.added":
            item = getattr(event, "item", None)
            if item and getattr(item, "type", None) == "mcp_call":
                item_id = getattr(item, "id", "")
                label = getattr(item, "server_label", "") or "?"
                name = getattr(item, "name", "") or "?"
                if item_id:
                    mcp_items[item_id] = (label, name)
                progress.log_waiting(f"{label}.{name} in corso...")

        elif event_type == "response.mcp_call_arguments.done":
            item_id = getattr(event, "item_id", "")
            arguments = getattr(event, "arguments", "") or ""
            label, name = mcp_items.get(item_id, ("?", "?"))
            progress.log_mcp_call(label, name, arguments)

        elif event_type == "response.mcp_call.completed":
            item_id = getattr(event, "item_id", "")
            label, name = mcp_items.get(item_id, ("?", "?"))
            progress.log(f"  ✓ {label}.{name} completata")

        elif event_type == "response.mcp_call.failed":
            item_id = getattr(event, "item_id", "")
            label, name = mcp_items.get(item_id, ("?", "?"))
            progress.log(f"  ✗ {label}.{name} fallita")

        elif event_type == "response.completed":
            final_response = getattr(event, "response", None)

    if final_response is None:
        raise RuntimeError("Stream MCP terminato senza response.completed")

    return final_response


async def run_research_turn(
    client: AsyncOpenAI,
    settings: Settings,
    state: ResearchState,
    *,
    turn_index: int,
    user_prompt: str,
    system_prompt: str,
    suggested_queries: list[str] | None = None,
    max_turns: int,
) -> TurnLog:
    kwargs: dict[str, Any] = {
        "model": settings.openai_model,
        "instructions": system_prompt,
        "input": user_prompt,
        "tools": settings.mcp_tools(),
        "timeout": settings.request_timeout_seconds,
    }
    if state.response_id:
        kwargs["previous_response_id"] = state.response_id

    progress.log_waiting(
        f"agent MCP avviato (timeout {int(settings.request_timeout_seconds)}s, "
        "può richiedere diversi minuti)..."
    )

    try:
        response = await _stream_research_response(client, kwargs)
    except Exception as exc:
        progress.log(
            f"  ! streaming fallito ({type(exc).__name__}: {exc}); "
            "attesa risposta senza eventi live..."
        )
        response = await client.responses.create(**kwargs)
        _log_mcp_calls_from_response(response)

    state.response_id = response.id
    assistant_text = _assistant_text_from_response(response)
    summary = _parse_turn_summary(assistant_text)
    tavily_calls, firecrawl_calls, mcp_calls = _count_mcp_calls(response)

    state.tavily_calls += tavily_calls
    state.firecrawl_calls += firecrawl_calls
    _ingest_mcp_outputs(state, response, turn_index)

    if summary.queries_executed:
        for query in summary.queries_executed:
            progress.log(f"  query (report agente): {query}")

    turn = TurnLog(
        turn_index=turn_index,
        missing_paths=state.missing_paths(),
        suggested_queries=suggested_queries or [],
        queries_executed=summary.queries_executed,
        paths_with_evidence=summary.paths_with_evidence,
        tavily_calls=tavily_calls,
        firecrawl_calls=firecrawl_calls,
        assistant_summary=summary.notes or assistant_text[:1500],
        response_id=response.id,
    )
    state.record_turn(turn)

    progress.log(
        f"Turno {turn_index + 1}/{max_turns} completato: "
        f"{tavily_calls} tavily, {firecrawl_calls} firecrawl, "
        f"{len(state.sources)} fonti totali, "
        f"+{len(summary.paths_with_evidence)} campi con evidenza"
    )
    if summary.notes:
        progress.log(f"  nota: {summary.notes[:300]}")

    return turn
