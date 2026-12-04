import asyncio
import os
from contextlib import asynccontextmanager, suppress
from enum import Enum
from pathlib import Path
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from filelock import FileLock
from pydantic import BaseModel, ConfigDict, Field

from .engine import AceEngine
from .native import NativeEngine
from .songwriter import LANGUAGES
from .store import Library, QueueFull
from .worker import run


SongLanguage = Enum("SongLanguage", {code: code for code in LANGUAGES}, type=str)


class Song(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True, extra="forbid", use_enum_values=True
    )
    prompt: str = Field(min_length=3, max_length=2000)
    seconds: Literal[30, 60, 90, 120, 180, 210, 240] = 30
    language: SongLanguage = "en"
    instrumental: bool = False
    preview: bool = False
    lyrics: str = Field(default="", max_length=8000)
    caption: str = Field(default="", max_length=4000)


def create_app(data=None, engine_factory=None):
    root = Path(data or os.getenv("SONGCRAFT_DATA", "data/studio")).resolve()

    @asynccontextmanager
    async def lifespan(app):
        root.mkdir(exist_ok=True, parents=True)
        with FileLock(root / "studio.lock", timeout=0):
            app.state.library = Library(root)
            provider = os.getenv("ACE_PROVIDER", "native")
            if provider not in {"native", "official"}:
                raise ValueError("ACE_PROVIDER must be native or official")
            engine = (
                engine_factory or (NativeEngine if provider == "native" else AceEngine)
            )()
            app.state.engine = engine
            worker = asyncio.create_task(run(app.state.library, engine))
            try:
                yield
            finally:
                worker.cancel()
                with suppress(asyncio.CancelledError):
                    await worker
                await engine.client.aclose()

    app = FastAPI(title="Songcraft", lifespan=lifespan)

    @app.get("/api/engine")
    async def health():
        try:
            reply = await app.state.engine.client.get("/health", timeout=3)
            reply.raise_for_status()
            return {"online": reply.json().get("code", 200) == 200}
        except (httpx.HTTPError, ValueError, AttributeError):
            return {"online": False}

    @app.post("/api/songs", status_code=202)
    def create(song: Song):
        try:
            return app.state.library.create(song.model_dump())
        except QueueFull:
            raise HTTPException(
                429, "The render queue is full. Try again after a take finishes."
            )

    @app.get("/api/songs")
    def songs(offset: int = Query(0, ge=0)):
        return app.state.library.recent(offset)

    @app.get("/api/songs/{key}")
    def get_song(key: str):
        row = app.state.library.get(key)
        if not row:
            raise HTTPException(404, "Take not found")
        return row

    @app.get("/api/songs/{key}/audio")
    def audio(key: str, download: bool = False):
        row = get_song(key)
        path = root / (row["id"] + ".wav")
        if row["state"] != "ready" or not path.is_file():
            raise HTTPException(404, "Audio unavailable")
        return FileResponse(
            path,
            media_type="audio/wav",
            filename=f"songcraft-{key[:8]}.wav" if download else None,
        )

    dist = Path(__file__).resolve().parents[1] / "web" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True))
    return app


app = create_app()
