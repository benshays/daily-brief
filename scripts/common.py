"""Shared helpers: config loading, paths, dates, and a pause_turn-aware
Claude call for server-tool (web search) turns."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

# Sentinel a research topic returns when nothing significant happened. Shared
# by research.py (which must not mistake it for a failed call) and
# write_script.py (which drops those topics from the episode entirely).
QUIET_MARKER = "NO_SIGNIFICANT_NEWS"

REPO_ROOT = Path(__file__).resolve().parent.parent
RESEARCH_DIR = REPO_ROOT / "research"
SCRIPT_DIR = REPO_ROOT / "script"
EPISODES_DIR = REPO_ROOT / "episodes"


def load_config() -> dict:
    with open(REPO_ROOT / "config.yaml", "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def today_str(cfg: dict) -> str:
    """Episode date (YYYY-MM-DD). Override with BRIEF_DATE for testing."""
    override = os.environ.get("BRIEF_DATE")
    if override:
        return override
    tz = ZoneInfo(cfg.get("timezone", "UTC"))
    return datetime.now(tz).date().isoformat()


def human_date(cfg: dict) -> str:
    """e.g. 'Thursday, August 21, 2026' for use inside prompts."""
    d = datetime.fromisoformat(today_str(cfg))
    return d.strftime("%A, %B %-d, %Y")


def research_path(date: str) -> Path:
    return RESEARCH_DIR / f"{date}.md"


def script_path(date: str) -> Path:
    return SCRIPT_DIR / f"{date}.txt"


def episode_path(date: str) -> Path:
    return EPISODES_DIR / f"{date}.mp3"


def _text_from(message) -> str:
    return "".join(b.text for b in message.content if b.type == "text").strip()


def _search_errors(message) -> list[str]:
    """Error codes from any web_search_tool_result blocks in a response.

    A successful result block's .content is a list of results; an errored one
    is a single error object. Branch on that rather than indexing blindly.
    """
    codes = []
    for block in message.content:
        if getattr(block, "type", None) != "web_search_tool_result":
            continue
        content = getattr(block, "content", None)
        if content is not None and not isinstance(content, list):
            codes.append(str(getattr(content, "error_code", "unknown")))
    return codes


def run_with_search(client, *, model: str, effort: str, system: str,
                    user: str, tools: list, max_tokens: int = 8000,
                    max_pauses: int = 6) -> str:
    """Single-shot Claude call that may use server-side web search.

    Streamed, so a long search turn can't trip the SDK's HTTP request timeout.
    Long web-search turns can also stop with stop_reason == "pause_turn"; we
    resume by echoing the assistant content back until the turn completes.
    """
    messages = [{"role": "user", "content": user}]
    last = None
    search_errors: list[str] = []
    for _ in range(max_pauses + 1):
        with client.messages.stream(
            model=model,
            max_tokens=max_tokens,
            system=system,
            tools=tools,
            output_config={"effort": effort},
            messages=messages,
        ) as stream:
            last = stream.get_final_message()
        search_errors.extend(_search_errors(last))
        if last.stop_reason == "refusal":
            details = getattr(last, "stop_details", None)
            raise RuntimeError(f"Claude refused: {getattr(details, 'category', '?')}")
        if last.stop_reason != "pause_turn":
            break
        # Paused mid-turn: append the partial assistant turn and continue.
        messages.append({"role": "assistant", "content": last.content})

    text = _text_from(last)
    # Server-tool failures come back as HTTP 200 with an error block, never as
    # an exception. If search broke AND we got no sourced items out of it, the
    # model has almost certainly returned an apology instead of research.
    if search_errors and "Source:" not in text:
        raise RuntimeError(f"web search failed: {', '.join(sorted(set(search_errors)))}")
    return text
