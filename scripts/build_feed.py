"""Stage 4 — Feed build + prune.

Scan episodes/*.mp3, keep the newest `retention` of them (deleting older MP3s
from the working tree), and regenerate feed.xml as a podcast-standard RSS feed
pointing at the GitHub Pages URLs.
"""

from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo

from feedgen.feed import FeedGenerator

from common import EPISODES_DIR, REPO_ROOT, load_config


def episode_duration_seconds(path) -> int | None:
    try:
        from pydub import AudioSegment
        return int(len(AudioSegment.from_mp3(path)) / 1000)
    except Exception:
        return None


def main() -> None:
    cfg = load_config()
    pod = cfg["podcast"]
    base_url = pod["base_url"].rstrip("/")
    tz = ZoneInfo(cfg.get("timezone", "UTC"))

    EPISODES_DIR.mkdir(parents=True, exist_ok=True)
    episodes = sorted(EPISODES_DIR.glob("*.mp3"), key=lambda p: p.stem)

    # Prune oldest beyond the retention window.
    retention = int(cfg.get("retention", 14))
    if len(episodes) > retention:
        for old in episodes[:-retention]:
            print(f"Pruning {old.name}")
            old.unlink()
        episodes = episodes[-retention:]

    fg = FeedGenerator()
    fg.load_extension("podcast")
    fg.title(pod["title"])
    fg.link(href=base_url, rel="alternate")
    fg.description(pod["description"])
    fg.language(pod.get("language", "en-us"))
    fg.author({"name": pod["author"], "email": pod["email"]})
    fg.podcast.itunes_author(pod["author"])
    fg.podcast.itunes_owner(name=pod["author"], email=pod["email"])
    fg.podcast.itunes_category(pod.get("category", "News"))
    fg.podcast.itunes_explicit("no")

    cover = REPO_ROOT / "cover.jpg"
    if cover.exists():
        fg.podcast.itunes_image(f"{base_url}/cover.jpg")
        fg.logo(f"{base_url}/cover.jpg")

    # Add ascending so the default prepend leaves newest first in the feed.
    for path in episodes:
        date = path.stem
        url = f"{base_url}/episodes/{path.name}"
        pub = datetime.combine(datetime.fromisoformat(date), time(6, 0), tzinfo=tz)

        fe = fg.add_entry()
        fe.id(url)
        fe.title(f"{pod['title']} — {datetime.fromisoformat(date).strftime('%B %-d, %Y')}")
        fe.description(f"Your daily brief for {date}.")
        fe.enclosure(url, str(path.stat().st_size), "audio/mpeg")
        fe.pubDate(pub)
        dur = episode_duration_seconds(path)
        if dur is not None:
            fe.podcast.itunes_duration(dur)

    out = REPO_ROOT / "feed.xml"
    fg.rss_file(str(out), pretty=True)
    print(f"Wrote {out} with {len(episodes)} episode(s)")


if __name__ == "__main__":
    main()
