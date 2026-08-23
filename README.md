# Daily Personal News Brief

An automated pipeline that every weekday morning researches the news, writes a
single-narrator spoken script, turns it into an MP3, and publishes it as a
podcast you can subscribe to in any app that supports "add by URL"
(Overcast, Pocket Casts, Apple Podcasts — not Spotify).

Episode length is deliberately variable (usually 5–10 minutes): topics with
nothing significant are dropped entirely rather than padded, a topic having a
big day gets more room, and a genuinely major story leads regardless of which
topic it came from. Tune this via `min_words`/`max_words` and the topic order
in `config.yaml`.

Everything runs on **GitHub Actions** (scheduling) and **GitHub Pages**
(hosting), so it doesn't depend on your laptop being awake. The only paid piece
is the Claude API (~$5–8/month); Google TTS and GitHub stay in free tiers.

## Pipeline

```
research.py  →  write_script.py  →  tts.py       →  build_feed.py
(Claude +       (Claude →           (Google TTS →    (feed.xml +
 web search)     script)            episode MP3)     prune old)
```

Files land in `research/`, `script/`, `episodes/`, and `feed.xml`, all committed
back to the repo by the Actions run.

## One-time setup

### 1. Accounts / credentials (you do these — I never handle keys)
- **Anthropic:** create an API key at console.anthropic.com and enable billing.
- **Google Cloud:** create a project, enable the **Cloud Text-to-Speech API**,
  create a **service account**, and download a **JSON key**. (Billing must be
  enabled even though you stay in the free tier.)

### 2. Push this repo to GitHub, then:
- **Settings → Secrets and variables → Actions → New repository secret:**
  - `ANTHROPIC_API_KEY` — your Anthropic key.
  - `GCP_TTS_KEY` — paste the entire Google service-account JSON.
- **Settings → Pages:** deploy from branch `main`, folder `/ (root)`.

### 3. Edit `config.yaml`
- Set `podcast.base_url` to `https://<your-username>.github.io/<repo-name>`.
- Set `podcast.title`, `podcast.author`, and a **public** `podcast.email`.
- Pick a voice (see comments in the file).

### 4. Test before scheduling
- Run the workflow by hand: **Actions → daily-brief → Run workflow**.
- Confirm it commits an episode and updates `feed.xml`.
- Subscribe in your podcast app using `https://<...>.github.io/<repo>/feed.xml`.

The cron schedule (in `.github/workflows/brief.yml`) then runs it daily.

## Running locally (for build-order steps 1–2)

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...
export GOOGLE_APPLICATION_CREDENTIALS=/path/to/gcp-key.json   # only needed for tts.py
export BRIEF_DATE=2026-08-21          # optional: pin the date

python scripts/research.py            # → research/<date>.md
python scripts/write_script.py        # → script/<date>.txt   (read this first!)
python scripts/tts.py                 # → episodes/<date>.mp3  (needs ffmpeg)
python scripts/build_feed.py          # → feed.xml
```

Iterate on `research/` and `script/` output by tuning the `topics` guidance and
`min_words`/`max_words` in `config.yaml` before you bother with audio.

## Moving this project to another machine / GitHub account

The whole project is this folder — copy it over (e.g. unzip `daily-brief.zip`).
Credentials are **not** in the folder by design; set them up fresh on the new
setup.

**On the new computer, once:**
1. Install prerequisites:
   - Python 3.10+
   - ffmpeg — on macOS: `brew install ffmpeg`
   - git and gh (for pushing to GitHub)
2. `cd daily-brief && pip install -r requirements.txt`
3. If the new GitHub username isn't `benshays`, edit `config.yaml`:
   `base_url: "https://<NEW-USERNAME>.github.io/daily-brief"`
4. Set up credentials (see Part A/Part 1 above): an Anthropic API key and a
   Google TTS service-account JSON. These become env vars locally and GitHub
   secrets in Actions — never commit them.

**Then resume the normal flow:**
5. Smoke test locally:
   ```bash
   export ANTHROPIC_API_KEY=sk-ant-...
   export GOOGLE_APPLICATION_CREDENTIALS=/path/to/gcp-key.json
   python scripts/research.py && python scripts/write_script.py && python scripts/tts.py && python scripts/build_feed.py
   ```
6. Create a **public** GitHub repo named `daily-brief` and push this folder
   (public is required for free Pages + unlimited Actions).
7. Add repo secrets `ANTHROPIC_API_KEY` and `GCP_TTS_KEY` (paste the whole
   Google JSON), e.g.:
   ```bash
   gh secret set ANTHROPIC_API_KEY
   gh secret set GCP_TTS_KEY < /path/to/gcp-key.json
   ```
8. Settings → Pages → deploy from branch `main`, folder `/ (root)`.
9. Actions → daily-brief → **Run workflow** to test, then subscribe your
   podcast app to `https://<username>.github.io/daily-brief/feed.xml`.

## Notes / gotchas
- **DST:** GitHub cron is UTC and ignores daylight saving. `0 12 * * *` is 5 AM
  PDT / 4 AM PST — nudge it twice a year if the hour matters.
- **Scheduled workflows auto-disable after 60 days of no repo activity;** daily
  commits keep it alive.
- **Optional cover art:** drop a square `cover.jpg` in the repo root and the feed
  will reference it (some apps show a placeholder without one).
- **Git history growth:** pruning removes old MP3s from the tree but not from
  history. Fine for a personal repo; squash or recreate yearly if it bothers you.
