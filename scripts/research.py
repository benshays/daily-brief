"""Stage 1 — Research.

For each configured topic, ask Claude (with the web_search server tool) for the
most important stories in the last ~24 hours, and write one combined markdown
file to research/YYYY-MM-DD.md with source URLs for later fact-checking.

Topics are researched concurrently. Each one is checkpointed to
research/.partial-<date>/ as soon as it returns, so a crash part-way through
never discards completed topics (or the API spend behind them). Re-running
picks up where it left off; delete that directory to force a clean re-research.

Requires ANTHROPIC_API_KEY.
"""

from __future__ import annotations

import re
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import anthropic

from common import (QUIET_MARKER, RESEARCH_DIR, human_date, load_config,
                    research_path, run_with_search, today_str)

SYSTEM = (
    "You are a news researcher assembling a daily brief. You search the web for "
    "recent, source-backed stories and report them factually and concisely. "
    "You never invent stories, quotes, or URLs — every claim is grounded in a "
    "search result. If little happened in a topic today, say so plainly rather "
    "than padding."
)


def topic_prompt(cfg: dict, topic: dict) -> str:
    return (
        f"Today is {human_date(cfg)}. Research the topic \"{topic['name']}\" for a "
        f"personal daily news brief.\n\n"
        f"What counts as relevant here:\n{topic['guidance']}\n\n"
        "Search the web for the most important developments from roughly the last "
        "24 hours (prefer today; include yesterday if today is quiet). Then write "
        "AT MOST 3 items — only the ones that genuinely matter. For each item:\n"
        "- One bolded headline line.\n"
        "- 2–4 sentences of factual summary (who/what/why it matters).\n"
        "- A 'Source:' line with the publication name and full URL.\n\n"
        "One strong item is a better answer than three padded ones. 3 is a ceiling "
        "for a genuinely big day, not a target — most days should produce 1 or 2. "
        "Do not include routine or minor items (a B-list actor retiring, a small "
        "funding round, an incremental product update, a premiere date, a routine "
        "casting announcement) to reach a count.\n"
        "Judge this topic on its own: if today is a slow news day for it, say so "
        f"rather than promoting your best mediocre story. Reply with exactly "
        f"{QUIET_MARKER} and nothing else — that is a valid and useful answer, and "
        "the topic will simply be left out of the episode. Expect to do this "
        "regularly; a topic that is quiet most days is behaving correctly.\n\n"
        "SOURCES — this is read aloud as fact, so attribution quality matters:\n"
        "- Cite the outlet that actually reported the story. Prefer primary "
        "reporting and established outlets (Reuters, AP, Bloomberg, WSJ, NYT, "
        "FT, CNBC, The Verge, TechCrunch, and reputable local press).\n"
        "- Do NOT cite content-farm or aggregator posts — 'top tech news today' "
        "roundups, SEO listicles, blog summaries of someone else's reporting. If "
        "you found a story through one, follow it to the original report and cite "
        "that instead.\n"
        "- Link the specific article, not a section front or homepage. A URL "
        "ending in a bare domain or a category page is not an acceptable source.\n"
        "- Be especially careful with striking figures — revenue, valuations, "
        "casualty counts, poll numbers. Attribute them to an outlet that reported "
        "them directly, and name that outlet in the summary. If the only source "
        "you can find for a big number is an aggregator, leave the item out.\n\n"
        "Return only the items as Markdown. No preamble, no overall intro or "
        "conclusion — those are added later."
    )


def partial_dir(date: str) -> Path:
    return RESEARCH_DIR / f".partial-{date}"


def checkpoint_path(date: str, index: int, topic: dict) -> Path:
    slug = re.sub(r"[^a-z0-9]+", "-", topic["name"].lower()).strip("-")
    return partial_dir(date) / f"{index:02d}-{slug}.md"


def strip_preamble(body: str) -> str:
    """Drop any lead-in chatter before the first bolded headline.

    Despite the prompt asking for items only, the model routinely narrates its
    search process first ("Not too helpful, let me search more specifically...")
    and sometimes runs that straight into the first headline with no newline.
    Items always start at the first '**', so cut there.
    """
    marker = body.find("**")
    return body[marker:].strip() if marker > 0 else body.strip()


def research_topic(client, cfg: dict, date: str, tools: list,
                   index: int, topic: dict) -> str | None:
    """Research one topic, reusing a checkpoint if present.

    Returns the markdown body, or None if the topic failed — failures are not
    checkpointed, so the next run retries just those.
    """
    name = topic["name"]
    ckpt = checkpoint_path(date, index, topic)
    if ckpt.exists():
        body = ckpt.read_text(encoding="utf-8")
        print(f"  cached: {name} ({len(body.split())} words)", flush=True)
        return body

    print(f"  start:  {name}", flush=True)
    started = time.monotonic()
    try:
        body = run_with_search(
            client,
            model=cfg["model"],
            effort=cfg.get("research_effort", cfg.get("effort", "medium")),
            system=SYSTEM,
            user=topic_prompt(cfg, topic),
            tools=tools,
        )
    except Exception as exc:  # one bad topic shouldn't lose the whole brief
        print(f"  FAILED: {name} after {time.monotonic() - started:.0f}s: {exc}",
              flush=True)
        return None

    body = strip_preamble(body)
    if QUIET_MARKER in body:
        # A real answer, not a failure: nothing worth covering today. Checkpoint
        # it so a re-run doesn't pay to re-ask.
        body = QUIET_MARKER
        print(f"  quiet:  {name} in {time.monotonic() - started:.0f}s "
              f"(nothing significant)", flush=True)
    elif "Source:" not in body:
        # Search may have silently degraded without erroring; don't cache junk.
        print(f"  FAILED: {name} after {time.monotonic() - started:.0f}s: "
              f"no sourced items returned", flush=True)
        return None
    else:
        print(f"  done:   {name} in {time.monotonic() - started:.0f}s "
              f"({len(body.split())} words)", flush=True)

    ckpt.write_text(body, encoding="utf-8")
    return body


def main() -> None:
    cfg = load_config()
    date = today_str(cfg)
    client = anthropic.Anthropic(
        timeout=cfg.get("request_timeout_seconds", 300),
        max_retries=cfg.get("max_retries", 1),
    )

    tools = [{
        "type": "web_search_20260209",
        "name": "web_search",
        "max_uses": cfg.get("max_searches_per_topic", 6),
        "user_location": {
            "type": "approximate",
            "city": "San Francisco",
            "region": "California",
            "country": "US",
            "timezone": cfg.get("timezone", "America/Los_Angeles"),
        },
    }]

    topics = cfg["topics"]
    workers = max(1, min(cfg.get("max_parallel_topics", 3), len(topics)))
    partial_dir(date).mkdir(parents=True, exist_ok=True)

    print(f"Researching {len(topics)} topics, {workers} at a time ...", flush=True)
    started = time.monotonic()

    def run_pass(indices: list[int]) -> dict[int, str]:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            done = pool.map(
                lambda i: research_topic(client, cfg, date, tools, i, topics[i]),
                indices,
            )
            return {i: body for i, body in zip(indices, done) if body is not None}

    results = run_pass(list(range(len(topics))))

    # Retry whatever failed, once. Search failures here are usually transient
    # (max_uses_exceeded under concurrency), and successful topics are already
    # checkpointed, so a retry only re-pays for the ones that actually broke.
    missing = [i for i in range(len(topics)) if i not in results]
    if missing:
        print(f"Retrying {len(missing)} failed topic(s): "
              f"{', '.join(topics[i]['name'] for i in missing)}", flush=True)
        results.update(run_pass(missing))

    bodies = [results.get(i) for i in range(len(topics))]
    failed = [t["name"] for t, b in zip(topics, bodies) if b is None]
    if len(failed) == len(topics):
        raise SystemExit("All topics failed; leaving checkpoints in place.")

    sections = [f"# Daily Brief Research — {human_date(cfg)}\n"]
    for topic, body in zip(topics, bodies):
        text = body if body is not None else "_Research failed for this topic._"
        sections.append(f"## {topic['name']}\n\n{text}\n")

    RESEARCH_DIR.mkdir(parents=True, exist_ok=True)
    out = research_path(date)
    out.write_text("\n".join(sections), encoding="utf-8")

    elapsed = time.monotonic() - started
    if failed:
        # Keep checkpoints so a re-run retries only the failures.
        print(f"Wrote {out} in {elapsed:.0f}s — FAILED: {', '.join(failed)}")
        print(f"Re-run to retry just those; {partial_dir(date)} kept.")
    else:
        shutil.rmtree(partial_dir(date), ignore_errors=True)
        print(f"Wrote {out} in {elapsed:.0f}s (all {len(topics)} topics)")


if __name__ == "__main__":
    main()
