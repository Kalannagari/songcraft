import asyncio
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import soundfile as sf


class EngineError(Exception):
    """A diagnostic suitable for display in the studio."""


class AceEngine:
    def __init__(self):
        self.url = os.getenv("ACE_URL", "http://127.0.0.1:8001").rstrip("/")
        key = os.getenv("ACE_API_KEY")
        self.client = httpx.AsyncClient(
            base_url=self.url,
            timeout=300,
            headers={"Authorization": f"Bearer {key}"} if key else {},
        )

    async def request(self, route, body):
        try:
            response = await self.client.post(route, json=body)
            response.raise_for_status()
            envelope = response.json()
            if envelope.get("code", 200) != 200 or envelope.get("error"):
                raise EngineError(
                    "ACE-Step rejected the request. Check the generation engine log."
                )
            return envelope["data"]
        except httpx.ConnectError as exc:
            raise EngineError(
                "Cannot reach ACE-Step. Start the generation engine or configure ACE_URL, then retry."
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise EngineError(
                f"Generation engine returned HTTP {exc.response.status_code}. Check engine configuration."
            ) from exc

    async def plan(self, song):
        if song["instrumental"]:
            return song["prompt"], "[Instrumental]"
        if song.get("lyrics"):
            return song.get("caption") or song["prompt"], song["lyrics"]
        result = await self.request(
            "/v1/create_sample",
            {
                "query": f"{song['prompt']}\nWrite lyrics suitable for a {song['seconds']}-second song.",
                "vocal_language": song["language"],
                "instrumental": False,
            },
        )
        lyrics = result.get("lyrics", "").strip()
        if not lyrics:
            raise EngineError(
                "The songwriter returned empty lyrics. Try a more specific prompt."
            )
        return result.get("caption") or song["prompt"], lyrics

    async def submit(self, song):
        data = await self.request(
            "/release_task",
            {
                "prompt": song["caption"],
                "lyrics": song["lyrics"],
                "vocal_language": song["language"],
                "audio_duration": song["seconds"],
                "audio_format": "wav",
                **({"key_scale": song["key_scale"]} if song.get("key_scale") else {}),
                "batch_size": 1,
                "thinking": False,
                "use_format": False,
                "use_cot_caption": False,
                "use_cot_language": False,
                "use_random_seed": True,
            },
        )
        return data["task_id"]

    async def result(self, task_id):
        while True:
            rows = await self.request("/query_result", {"task_id_list": [task_id]})
            if not rows:
                raise EngineError("The engine lost this task. Generate a new take.")
            row = rows[0]
            if row["status"] == 2:
                raise EngineError(
                    "ACE-Step could not render this take. Check engine memory and logs."
                )
            if row["status"] == 1:
                result = row["result"]
                return (json.loads(result) if isinstance(result, str) else result)[0][
                    "file"
                ]
            await asyncio.sleep(2)

    async def save(self, route, destination: Path):
        url = urlsplit(route)
        if url.scheme or url.netloc or url.path != "/v1/audio":
            raise EngineError("The engine returned an unexpected audio location.")
        size = 0
        async with self.client.stream("GET", route) as response:
            response.raise_for_status()
            with destination.open("wb") as output:
                async for block in response.aiter_bytes():
                    size += len(block)
                    if size > 128 * 1024 * 1024:
                        raise EngineError("Rendered audio exceeds the download limit.")
                    output.write(block)


def verify_audio(path):
    with sf.SoundFile(path) as track:
        if track.format not in ("WAV", "WAVEX") or not track.frames:
            raise EngineError("The renderer returned an empty or invalid WAV.")
        frames = 0
        peak = 0.0
        for block in track.blocks(blocksize=65536, dtype="float32"):
            frames += len(block)
            peak = max(peak, float(abs(block).max()))
        if frames != track.frames or peak < 0.00001:
            raise EngineError("The rendered WAV is incomplete or silent.")
        return round(frames / track.samplerate, 2)
