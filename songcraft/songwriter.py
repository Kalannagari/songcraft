"""Write short, singable lyrics before passing them to the music renderer."""

import httpx

from .engine import EngineError

LANGUAGES = {
    "en": "English",
    "es": "Spanish",
    "fr": "French",
    "hi": "Hindi",
    "ja": "Japanese",
}


async def write_lyrics(client, url, song):
    lines = {30: 6, 60: 12, 90: 18}[song["seconds"]]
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
                        f"Write {lines} short lines for a {song['seconds']}-second song in {LANGUAGES[song['language']]}. "
                        f"Song brief: {song['prompt']}"
                    ),
                },
            ],
            "temperature": 0.65,
            "max_tokens": 400 if lines < 10 else 750,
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
