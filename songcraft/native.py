"""Adapter for the asynchronous GGML ACE-Step server on a local machine."""

import asyncio
import os
from email import policy
from email.parser import BytesParser

import httpx

from .engine import EngineError
from .songwriter import write_lyrics


class NativeEngine:
    def __init__(self):
        self.client = httpx.AsyncClient(
            base_url=os.getenv("ACE_URL", "http://127.0.0.1:8085"), timeout=120
        )
        self.writer_url = os.getenv("SONGCRAFT_WRITER_URL", "http://127.0.0.1:8086")

    async def enqueue(self, route, data):
        try:
            response = await self.client.post(route, json=data)
            response.raise_for_status()
        except httpx.ConnectError as exc:
            raise EngineError(
                "Local engine offline. Start ace-server and retry this take."
            ) from exc
        return response.json()["id"]

    async def result(self, task):
        while True:
            response = await self.client.get("/job", params={"id": task})
            response.raise_for_status()
            state = response.json()["status"]
            if state == "done":
                return task
            if state in {"failed", "cancelled"}:
                raise EngineError(
                    "Local engine could not finish this take. Check its console for details."
                )
            await asyncio.sleep(1)

    async def plan(self, song):
        if song["instrumental"]:
            return song["prompt"], "[Instrumental]"
        if song.get("lyrics"):
            return song.get("caption") or song["prompt"], song["lyrics"]
        if self.writer_url:
            try:
                lyrics = await write_lyrics(self.client, self.writer_url, song)
            except httpx.ConnectError as exc:
                raise EngineError(
                    "Local lyric writer offline. Start the engine launcher and retry."
                ) from exc
            return song["prompt"], lyrics
        task = await self.enqueue(
            "/lm",
            {
                "lm_mode": "inspire",
                "caption": song["prompt"],
                "duration": song["seconds"],
                "vocal_language": song["language"],
            },
        )
        await self.result(task)
        response = await self.client.get("/job", params={"id": task, "result": 1})
        response.raise_for_status()
        plan = response.json()[0]
        if not plan.get("lyrics", "").strip():
            raise EngineError(
                "The local songwriter returned no lyrics. Try a more specific prompt."
            )
        return plan.get("caption") or song["prompt"], plan["lyrics"]

    async def submit(self, song):
        return await self.enqueue(
            "/synth",
            {
                "caption": song["caption"],
                "lyrics": song["lyrics"],
                "duration": song["seconds"],
                "vocal_language": song["language"],
                "output_format": "wav16",
                **({"keyscale": song["key_scale"]} if song.get("key_scale") else {}),
                "seed": -1,
                "synth_batch_size": 1,
            },
        )

    async def save(self, task, destination):
        async with self.client.stream(
            "GET", "/job", params={"id": task, "result": 1}
        ) as response:
            response.raise_for_status()
            content_type = response.headers.get("content-type", "")
            parser = bytearray()
            async for block in response.aiter_bytes():
                parser.extend(block)
                if len(parser) > 128 * 1024 * 1024:
                    raise EngineError("Native audio result exceeds the download limit.")
        if content_type.startswith("audio/"):
            destination.write_bytes(parser)
            return
        message = BytesParser(policy=policy.default).parsebytes(
            b"Content-Type: " + content_type.encode("ascii") + b"\r\n\r\n" + parser
        )
        for part in message.iter_parts():
            if part.get_content_maintype() == "audio":
                destination.write_bytes(part.get_payload(decode=True))
                return
        raise EngineError("The local engine returned no audio.")
