"""Write short, singable lyrics before passing them to the music renderer."""

import json
from pathlib import Path

import httpx

from .engine import EngineError

LANGUAGES = json.loads(
    Path(__file__).with_name("languages.json").read_text(encoding="utf-8")
)


async def write_lyrics(client, url, song):
    lines = song["seconds"] // 5
    # The dedicated English-to-Telugu translator handles the final sung text.
    draft_language = (
        "English" if song["language"] == "te" else LANGUAGES[song["language"]]
    )
    response = await client.post(
        url.rstrip("/") + "/v1/chat/completions",
        json={
            "model": "songcraft-lyricist",
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Write original song lyrics inspired by the requested scene. "
                        "Use a concrete image from the prompt in the opening line, and a memorable chorus hook about its central subject. "
                        "Use only sung words and [Verse] or [Chorus] section labels. No title, commentary, or stage directions."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Write {lines} short lines for a {song['seconds']}-second song in {draft_language}. "
                        "Use the selected language even if the brief is written in another language. "
                        f"Song brief: {song['prompt']}"
                    ),
                },
            ],
            "temperature": 0.65,
            "max_tokens": min(1200, max(400, lines * 36)),
        },
    )
    try:
        response.raise_for_status()
        lyrics = response.json()["choices"][0]["message"]["content"].strip()
    except (
        httpx.HTTPStatusError,
        ValueError,
        KeyError,
        IndexError,
        AttributeError,
    ) as exc:
        raise EngineError(
            "The lyric writer returned an invalid response. Review its log and retry."
        ) from exc
    if not lyrics or len(lyrics) > 8000:
        raise EngineError(
            "The lyric writer returned an unusable draft. Try another take."
        )
    # Small writers sometimes repeat whole sections past the requested duration.
    draft = []
    sung_lines = 0
    for line in lyrics.splitlines():
        draft.append(line)
        if line.strip() and not line.lstrip().startswith("["):
            sung_lines += 1
            if sung_lines == lines:
                break
    if not sung_lines:
        raise EngineError("The lyric writer returned section labels without lyrics.")
    return "\n".join(draft).strip()
