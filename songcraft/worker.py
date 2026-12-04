import asyncio
import logging
import os
import time

from .engine import EngineError, verify_audio
from .telugu import prepare_lyrics
from .telugu_voice import mix_lead

log = logging.getLogger(__name__)


async def process(library, engine, song):
    key = song["id"]
    if not song.get("caption") or not song.get("lyrics"):
        library.update(key, "planning")
        caption, lyrics = await engine.plan(song)
        library.update(key, "planning", caption=caption, lyrics=lyrics)
        song = library.get(key)
    if (
        song["language"] == "te"
        and not song["instrumental"]
        and not song.get("remote_id")
    ):
        lyrics = await asyncio.to_thread(prepare_lyrics, song["lyrics"])
        direction = "Telugu-language song; sing these Telugu lyrics with clear Telugu pronunciation."
        caption = song["caption"]
        if not caption.startswith(direction):
            caption = f"{direction} {caption}"
        library.update(key, "planning", caption=caption, lyrics=lyrics)
        song = library.get(key)
    if song["preview"]:
        library.update(key, "draft")
        return
    if not song.get("remote_id"):
        telugu_lead = song["language"] == "te" and not song["instrumental"]
        render = song
        if telugu_lead:
            render = dict(
                song,
                lyrics="[Instrumental]",
                instrumental=True,
                language="unknown",
                caption="Instrumental accompaniment in C major, no singing or speech. "
                + song["prompt"],
                key_scale="C major",
            )
        task = await engine.submit(render)
        library.update(key, "rendering", remote_id=task, telugu_lead=telugu_lead)
        song = library.get(key)
    else:
        task = song["remote_id"]
    route = await engine.result(task)
    library.update(key, "verifying")
    target = library.directory / f"{key}.wav"
    temp = target.with_suffix(".part")
    backing = target.with_suffix(".backing")
    try:
        if song.get("telugu_lead"):
            await engine.save(route, backing)
            await asyncio.to_thread(mix_lead, backing, temp, song["lyrics"])
        else:
            await engine.save(route, temp)
        duration = await asyncio.to_thread(verify_audio, temp)
        if abs(duration - song["seconds"]) > max(3, song["seconds"] * 0.15):
            raise EngineError(
                "Audio duration differs from the requested take. Try generating again."
            )
        os.replace(temp, target)
        library.update(key, "ready", actual_seconds=duration, finished=time.time())
    finally:
        temp.unlink(missing_ok=True)
        backing.unlink(missing_ok=True)


async def run(library, engine):
    while True:
        song = library.next_job()
        if not song:
            await asyncio.sleep(0.5)
            continue
        key = song["id"]
        try:
            started = song.get("started") or time.time()
            library.update(key, song["state"], started=started)
            async with asyncio.timeout(max(0, started + 3600 - time.time())):
                await process(library, engine, song)
        except EngineError as exc:
            library.update(key, "failed", error=str(exc))
        except TimeoutError:
            library.update(
                key,
                "failed",
                error="Generation timed out. Check the engine and try another take.",
            )
        except Exception:
            log.exception("Generation failed for %s", key)
            library.update(
                key,
                "failed",
                error="Generation failed. Check the studio and engine logs, then retry.",
            )
