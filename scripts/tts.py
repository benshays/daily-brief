"""Stage 3 — Text-to-speech.

Convert script/YYYY-MM-DD.txt to episodes/YYYY-MM-DD.mp3 using Google Cloud
Text-to-Speech (a WaveNet voice). Google caps each synth request at 5000 bytes,
so the script is split into chunks, synthesized separately, and concatenated.

Requires GOOGLE_APPLICATION_CREDENTIALS pointing at a service-account JSON key,
and ffmpeg on PATH (used by pydub).
"""

from __future__ import annotations

import io
import re

from google.cloud import texttospeech
from pydub import AudioSegment

from common import EPISODES_DIR, episode_path, load_config, script_path, today_str

# Stay comfortably under Google's 5000-byte per-request limit.
MAX_CHUNK_BYTES = 4000


def split_into_chunks(text: str) -> list[str]:
    """Group sentences into chunks under MAX_CHUNK_BYTES (measured in UTF-8 bytes)."""
    # Split on sentence boundaries while keeping the terminator.
    pieces = re.split(r"(?<=[.!?])\s+", text.strip())
    chunks: list[str] = []
    current = ""
    for piece in pieces:
        candidate = f"{current} {piece}".strip() if current else piece
        if len(candidate.encode("utf-8")) > MAX_CHUNK_BYTES and current:
            chunks.append(current)
            current = piece
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def build_audio_config(client, voice, voice_cfg: dict) -> texttospeech.AudioConfig:
    """Audio config for this voice, dropping params the voice won't accept.

    Newer tiers reject some knobs outright — Chirp3 voices 400 on any non-zero
    pitch ("This voice does not support pitch parameters"). Rather than hardcode
    which family supports what, probe once with a trivial request and fall back.
    """
    pitch = voice_cfg.get("pitch", 0.0)
    rate = voice_cfg.get("speaking_rate", 1.0)
    full = texttospeech.AudioConfig(
        audio_encoding=texttospeech.AudioEncoding.MP3,
        speaking_rate=rate,
        pitch=pitch,
    )
    if not pitch:
        return full  # nothing to reject

    try:
        client.synthesize_speech(
            input=texttospeech.SynthesisInput(text="."),
            voice=voice, audio_config=full,
        )
        return full
    except Exception as exc:
        if "pitch" not in str(exc).lower():
            raise
        print(f"  note: {voice_cfg['name']} rejects pitch; ignoring pitch={pitch}",
              flush=True)
        return texttospeech.AudioConfig(
            audio_encoding=texttospeech.AudioEncoding.MP3,
            speaking_rate=rate,
        )


def main() -> None:
    cfg = load_config()
    date = today_str(cfg)

    src = script_path(date)
    if not src.exists():
        raise SystemExit(f"No script found at {src}. Run write_script.py first.")
    text = src.read_text(encoding="utf-8")

    voice_cfg = cfg["voice"]
    client = texttospeech.TextToSpeechClient()
    voice = texttospeech.VoiceSelectionParams(
        language_code=voice_cfg["language_code"],
        name=voice_cfg["name"],
    )
    audio_config = build_audio_config(client, voice, voice_cfg)

    chunks = split_into_chunks(text)
    print(f"Synthesizing {len(chunks)} chunk(s)...", flush=True)

    combined = AudioSegment.empty()
    for i, chunk in enumerate(chunks, 1):
        resp = client.synthesize_speech(
            input=texttospeech.SynthesisInput(text=chunk),
            voice=voice,
            audio_config=audio_config,
        )
        combined += AudioSegment.from_mp3(io.BytesIO(resp.audio_content))
        print(f"  chunk {i}/{len(chunks)} ok", flush=True)

    EPISODES_DIR.mkdir(parents=True, exist_ok=True)
    out = episode_path(date)
    combined.export(out, format="mp3", bitrate="96k")
    print(f"Wrote {out} ({len(combined) / 1000:.0f}s, {out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
