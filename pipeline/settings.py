"""Environment and runtime settings."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Budget:
    max_turns: int = 6
    max_tavily_calls: int = 20
    max_firecrawl_calls: int = 15
    min_missing_to_continue: int = 1


@dataclass(frozen=True)
class Settings:
    tavily_api_key: str
    firecrawl_api_key: str
    openai_api_key: str
    openai_model: str
    artifacts_dir: Path
    budget: Budget
    request_timeout_seconds: float = 600.0
    max_source_chars: int = 120_000

    @property
    def tavily_mcp_url(self) -> str:
        return f"https://mcp.tavily.com/mcp/?tavilyApiKey={self.tavily_api_key}"

    @property
    def firecrawl_mcp_url(self) -> str:
        return "https://mcp.firecrawl.dev/v2/mcp"

    def mcp_tools(self) -> list[dict]:
        return [
            {
                "type": "mcp",
                "server_label": "tavily",
                "server_url": self.tavily_mcp_url,
                "require_approval": "never",
                "server_description": "Web search for technical documents and product pages.",
            },
            {
                "type": "mcp",
                "server_label": "firecrawl",
                "server_url": self.firecrawl_mcp_url,
                "headers": {"Authorization": f"Bearer {self.firecrawl_api_key}"},
                "require_approval": "never",
                "server_description": "Scrape URLs into clean markdown, including PDFs.",
            },
        ]


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return int(raw)


def load_settings(
    *,
    max_turns: int | None = None,
    max_tavily_calls: int | None = None,
    max_firecrawl_calls: int | None = None,
    artifacts_dir: Path | None = None,
) -> Settings:
    tavily_key = os.getenv("TAVILY_API_KEY", "").strip()
    firecrawl_key = os.getenv("FIRECRAWL_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not tavily_key:
        raise ValueError("TAVILY_API_KEY is required")
    if not firecrawl_key:
        raise ValueError("FIRECRAWL_API_KEY is required")
    if not openai_key:
        raise ValueError("OPENAI_API_KEY is required")

    budget = Budget(
        max_turns=max_turns
        if max_turns is not None
        else _int_env("MAX_TURNS", 6),
        max_tavily_calls=max_tavily_calls
        if max_tavily_calls is not None
        else _int_env("MAX_TAVILY_CALLS", 20),
        max_firecrawl_calls=max_firecrawl_calls
        if max_firecrawl_calls is not None
        else _int_env("MAX_FIRECRAWL_CALLS", 15),
        min_missing_to_continue=_int_env("MIN_MISSING_TO_CONTINUE", 1),
    )

    artifacts = artifacts_dir or Path(
        os.getenv("ARTIFACTS_DIR", str(PROJECT_ROOT / "artifacts"))
    )

    timeout_raw = os.getenv("REQUEST_TIMEOUT_SECONDS", "300")
    return Settings(
        tavily_api_key=tavily_key,
        firecrawl_api_key=firecrawl_key,
        openai_api_key=openai_key,
        openai_model=os.getenv("OPENAI_MODEL", "gpt-5.6").strip(),
        artifacts_dir=artifacts,
        budget=budget,
        request_timeout_seconds=float(timeout_raw),
    )
