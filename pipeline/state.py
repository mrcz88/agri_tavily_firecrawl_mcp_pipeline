"""Mutable research state across agent turns."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceDocument(StrictModel):
    url: str
    title: str | None = None
    markdown: str
    turn_index: int
    server_label: str | None = None
    tool_name: str | None = None


class TurnLog(StrictModel):
    turn_index: int
    missing_paths: list[str]
    suggested_queries: list[str] = Field(default_factory=list)
    queries_executed: list[str] = Field(default_factory=list)
    paths_with_evidence: list[str] = Field(default_factory=list)
    tavily_calls: int = 0
    firecrawl_calls: int = 0
    assistant_summary: str | None = None
    response_id: str | None = None


class TurnSummary(StrictModel):
    queries_executed: list[str] = Field(default_factory=list)
    paths_with_evidence: list[str] = Field(default_factory=list)
    notes: str | None = None


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def new_run_id() -> str:
    return str(uuid.uuid4())


def normalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if not parsed.scheme:
        return f"https://{url.strip()}"
    return url.strip()


@dataclass
class ResearchState:
    run_id: str
    manufacturer: str
    model: str
    market: str | None
    official_domains: list[str]
    requested_paths: list[str]
    paths_with_evidence: set[str] = field(default_factory=set)
    sources: dict[str, SourceDocument] = field(default_factory=dict)
    turns: list[TurnLog] = field(default_factory=list)
    tavily_calls: int = 0
    firecrawl_calls: int = 0
    response_id: str | None = None
    started_at: datetime = field(default_factory=utc_now)

    def missing_paths(self) -> list[str]:
        return sorted(
            path for path in self.requested_paths if path not in self.paths_with_evidence
        )

    def add_source(
        self,
        *,
        url: str,
        markdown: str,
        turn_index: int,
        title: str | None = None,
        server_label: str | None = None,
        tool_name: str | None = None,
    ) -> None:
        url = normalize_url(url)
        existing = self.sources.get(url)
        if existing is None or len(markdown) > len(existing.markdown):
            self.sources[url] = SourceDocument(
                url=url,
                title=title or (existing.title if existing else None),
                markdown=markdown,
                turn_index=turn_index,
                server_label=server_label,
                tool_name=tool_name,
            )

    def record_turn(self, turn: TurnLog) -> None:
        self.turns.append(turn)
        self.paths_with_evidence.update(turn.paths_with_evidence)

    def sources_context(self, max_chars: int) -> str:
        blocks: list[str] = []
        remaining = max_chars
        for source in self.sources.values():
            header = f"## {source.title or source.url}\nURL: {source.url}\n\n"
            body = source.markdown[: max(0, remaining - len(header))]
            block = header + body
            if not block.strip():
                continue
            blocks.append(block)
            remaining -= len(block)
            if remaining <= 0:
                break
        return "\n\n---\n\n".join(blocks)

    def to_config_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "manufacturer": self.manufacturer,
            "model": self.model,
            "market": self.market,
            "official_domains": self.official_domains,
            "requested_paths": self.requested_paths,
            "started_at": self.started_at.isoformat(),
        }


def extract_url_from_mcp_output(output: str) -> str | None:
    if not output:
        return None
    try:
        payload = json.loads(output)
    except json.JSONDecodeError:
        payload = None

    if isinstance(payload, dict):
        for key in ("url", "sourceURL", "source_url", "link"):
            value = payload.get(key)
            if isinstance(value, str) and value.startswith("http"):
                return value
        data = payload.get("data")
        if isinstance(data, dict):
            metadata = data.get("metadata") or {}
            if isinstance(metadata, dict):
                for key in ("url", "sourceURL", "source_url"):
                    value = metadata.get(key)
                    if isinstance(value, str) and value.startswith("http"):
                        return value

    match = re.search(r"https?://[^\s\"'<>]+", output)
    return match.group(0) if match else None


def extract_markdown_from_mcp_output(output: str) -> str:
    if not output:
        return ""
    try:
        payload = json.loads(output)
    except json.JSONDecodeError:
        return output

    if isinstance(payload, str):
        return payload

    if isinstance(payload, dict):
        for key in ("markdown", "content", "text", "raw_content"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value
        data = payload.get("data")
        if isinstance(data, dict):
            for key in ("markdown", "content", "text"):
                value = data.get(key)
                if isinstance(value, str) and value.strip():
                    return value
        results = payload.get("results")
        if isinstance(results, list):
            parts: list[str] = []
            for item in results:
                if isinstance(item, dict):
                    for key in ("content", "markdown", "raw_content"):
                        value = item.get(key)
                        if isinstance(value, str) and value.strip():
                            parts.append(value)
            if parts:
                return "\n\n".join(parts)

    return json.dumps(payload, ensure_ascii=False)
