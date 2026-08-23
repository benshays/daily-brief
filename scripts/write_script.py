"""Stage 2 — Script writing.

Turn research/YYYY-MM-DD.md into a single flowing, spoken-word script at
script/YYYY-MM-DD.txt: intro, natural transitions between topics, brief close.
No headers, no bullets, no URLs — it's meant to be read aloud.

Requires ANTHROPIC_API_KEY.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import anthropic

from common import (QUIET_MARKER, SCRIPT_DIR, human_date, load_config,
                    research_path, script_path, today_str)


def build_system(cfg: dict) -> str:
    """Anchor persona, named from config so the show has one source of truth."""
    show = cfg["podcast"]["title"]
    return (
        f"You write the on-air script for {show}, a weekday broadcast delivered by "
        "a single professional news anchor. You turn raw research notes into "
        "anchor copy: authoritative, composed, and plainly spoken, written for the "
        "ear rather than the eye. The anchor reports the news — they are not the "
        "listener's friend chatting, and they are not Ben, the person this "
        "program is made for."
    )


def next_episode_day(cfg: dict) -> str:
    """Weekday name of the next episode — the brief only runs Mon-Fri.

    Without this the sign-off says "catch you tomorrow" on a Friday, promising
    an episode that the weekday-only schedule won't publish until Monday.
    """
    day = datetime.fromisoformat(today_str(cfg)) + timedelta(days=1)
    while day.weekday() >= 5:  # 5=Saturday, 6=Sunday
        day += timedelta(days=1)
    return day.strftime("%A")


def build_prompt(cfg: dict, research: str) -> str:
    order = "\n".join(f"  {i}. {t['name']}"
                      for i, t in enumerate(cfg["topics"], 1))
    lo = cfg.get("min_words", 825)
    hi = cfg.get("max_words", 1650)
    nxt = next_episode_day(cfg)
    show = cfg["podcast"]["title"]
    return (
        f"Here is today's research ({human_date(cfg)}). Write the script for the "
        f"'{show}' episode.\n\n"
        "You are the editor as well as the writer. Decide what is worth the "
        "listener's time, how much time each story deserves, and what order they "
        "hear it in.\n\n"
        "LENGTH — an envelope, not a target:\n"
        f"- {lo}–{hi} words ({lo // 165}–{hi // 165} minutes) is the usual range, "
        f"and {hi} is a hard ceiling. But length is an OUTPUT of how much news "
        "there was, never something to write toward.\n"
        "- The research deliberately contains only what mattered — at most three "
        "items per topic, often fewer, sometimes none. Say what each story needs "
        f"and then stop. If that lands under {lo}, that is the correct answer, not "
        "a shortfall to make up.\n"
        "- Never stretch a story past what the research supports, add background "
        "the listener didn't ask for, or revisit a story later in the episode to "
        "fill time.\n\n"
        "WHAT TO COVER:\n"
        "- Include a story only if it genuinely matters to the listener. Cut "
        "routine items outright rather than giving them a sentence.\n"
        "- Never produce a rapid list of minor items strung together with "
        "semicolons — a premiere date, a casting announcement, a show ending its "
        "run, an actor confirming he won't return. If an item is only worth half "
        "a sentence, it is not worth including at all. Drop it and let the "
        "episode be shorter.\n"
        "- Research already filtered for significance, so most items belong in the "
        "episode — but it filtered per topic, without seeing the day as a whole. "
        "Cut anything that looks minor next to the rest of today's news.\n"
        f"- A topic marked {QUIET_MARKER}, or one with only trivial items, is "
        "omitted ENTIRELY — no 'nothing much in entertainment today' line. Just "
        "leave it out; its absence is the message.\n"
        "- Give a genuinely big story real room — several minutes if it earns it "
        "— rather than spreading time evenly across topics.\n\n"
        "ORDER:\n"
        "- If one story clearly dominates the day, lead with it whatever topic it "
        "came from, then continue with the standing order below.\n"
        "- Otherwise use this standing order of interest, skipping what you cut:\n"
        f"{order}\n\n"
        "MERGING:\n"
        "- Cover each story once. If the day's major world story is also the major "
        "political story, tell it a single time rather than revisiting it from a "
        "second angle.\n"
        "- Where stories genuinely connect (a chip deal and an AI buildout), link "
        "them in the narration instead of repeating context.\n\n"
        f"VOICE — this is anchor copy for {show}:\n"
        "- Deliver it as a news anchor would: measured, credible, and direct. "
        "Report the story rather than reacting to it.\n"
        "- Open the way a broadcast opens — greet the audience, give the date, "
        f"identify the program as {show}, and headline what's coming. Close with "
        "a clean anchor sign-off.\n"
        "- The anchor is an unnamed presenter, NOT Ben, and must never introduce "
        "themselves as Ben or claim the reporting as their own.\n"
        "- Attribute reporting out loud where it carries weight — 'Bloomberg "
        "reports', 'according to Reuters' — the way a broadcast does.\n"
        "- Keep it professional rather than chummy: no 'hey there', no jokey "
        "asides, no opinions about the stories. Warmth is fine; banter is not.\n\n"
        "STYLE:\n"
        "- One flowing spoken-word monologue: brief intro naming the date "
        "and what's ahead, then a short sign-off.\n"
        f"- The brief publishes weekdays only. The next episode is {nxt}, so the "
        f"sign-off must point to {nxt} — never say 'tomorrow' unless {nxt} really "
        "is tomorrow.\n"
        "- Smooth spoken transitions between subjects — do NOT announce section "
        "headers like 'Business:'. The listener should never hear the topic list.\n"
        "- Plain prose only: no markdown, no headings, no bullet points, no URLs, "
        "no citations read aloud.\n"
        "- Factual and even-handed. Spell out abbreviations the first time if they'd "
        "be unclear when spoken. Expand symbols (say 'percent', 'dollars').\n"
        "- Output ONLY the script text, ready to feed straight into text-to-speech.\n\n"
        "=== RESEARCH ===\n"
        f"{research}"
    )


def main() -> None:
    cfg = load_config()
    date = today_str(cfg)

    research_file = research_path(date)
    if not research_file.exists():
        raise SystemExit(f"No research found at {research_file}. Run research.py first.")
    research = research_file.read_text(encoding="utf-8")

    client = anthropic.Anthropic()
    resp = client.messages.create(
        model=cfg["model"],
        max_tokens=8000,
        system=build_system(cfg),
        output_config={"effort": cfg.get("effort", "medium")},
        messages=[{"role": "user", "content": build_prompt(cfg, research)}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude refused to write the script.")
    text = "".join(b.text for b in resp.content if b.type == "text").strip()

    SCRIPT_DIR.mkdir(parents=True, exist_ok=True)
    out = script_path(date)
    out.write_text(text + "\n", encoding="utf-8")
    print(f"Wrote {out} ({len(text.split())} words)")


if __name__ == "__main__":
    main()
