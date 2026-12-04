import asyncio
import io
import tempfile
import time
import unittest
import wave
from unittest.mock import patch
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from songcraft.app import create_app
from songcraft.engine import AceEngine, EngineError, verify_audio
from songcraft.native import NativeEngine
from songcraft.store import Library, QueueFull
from songcraft.telugu import prepare_lyrics


def fixture_audio(seconds=30):
    file = io.BytesIO()
    with wave.open(file, "wb") as out:
        out.setparams((1, 2, 8000, 0, "NONE", ""))
        out.writeframes(b"\x10\x00\xf0\xff" * (4000 * seconds))
    return file.getvalue()


def engine_for(handler, cls=AceEngine):
    engine = cls.__new__(cls)
    if cls is NativeEngine:
        engine.writer_url = ""
    engine.client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://test"
    )
    return engine


def await_take(api, key, expected):
    for _ in range(100):
        row = api.get("/api/songs/" + key).json()
        if row["state"] in {"ready", "failed", "draft"}:
            assert row["state"] == expected, row
            return row
        time.sleep(0.03)
    raise AssertionError("Worker did not finish")


class StudioTests(unittest.TestCase):
    def test_telugu_converts_legacy_english_draft_and_checks_every_line(self):
        with patch(
            "songcraft.telugu.translate_lines", return_value=["నా కల నిజమవుతుంది"]
        ) as translate:
            self.assertEqual(
                prepare_lyrics("Verse 1: My dream comes true\n[Chorus]\nనేను గెలుస్తాను"),
                "[Verse 1]\nనా కల నిజమవుతుంది\n[Chorus]\nనేను గెలుస్తాను",
            )
            translate.assert_called_once_with(["My dream comes true"])
        with patch("songcraft.telugu.translate_lines", return_value=["Still English"]):
            with self.assertRaises(EngineError):
                prepare_lyrics("My song")

    def test_preview_edit_render_reopen(self):
        import json

        requests = []

        def handle(req):
            requests.append(req)
            routes = {
                "/v1/create_sample": {
                    "caption": "Warm folk",
                    "lyrics": "Last train home",
                },
                "/release_task": {"task_id": "task-1"},
                "/query_result": [
                    {"status": 1, "result": '[{"file":"/v1/audio?path=x"}]'}
                ],
            }
            if req.url.path == "/v1/audio":
                return httpx.Response(200, content=fixture_audio())
            return httpx.Response(200, json={"code": 200, "data": routes[req.url.path]})

        with tempfile.TemporaryDirectory() as folder:
            app = create_app(folder, lambda: engine_for(handle))
            with TestClient(app) as api:
                self.assertEqual(
                    api.post("/api/songs", json={"prompt": " "}).status_code, 422
                )
                spec = {"prompt": "A folk song about a last train", "preview": True}
                draft = await_take(
                    api, api.post("/api/songs", json=spec).json()["id"], "draft"
                )
                take = api.post(
                    "/api/songs",
                    json=dict(
                        spec,
                        preview=False,
                        caption=draft["caption"],
                        lyrics="Edited chorus",
                    ),
                ).json()
                await_take(api, take["id"], "ready")
                sent = next(req for req in requests if req.url.path == "/release_task")
                self.assertEqual(json.loads(sent.content)["lyrics"], "Edited chorus")
            with TestClient(app) as api:
                self.assertEqual(len(api.get("/api/songs").json()), 2)
                audio = api.get(f"/api/songs/{take['id']}/audio?download=true")
                self.assertEqual(audio.content, fixture_audio())
                self.assertIn("attachment", audio.headers["content-disposition"])

    def test_native_http_multipart(self):
        payload = fixture_audio(240)

        def handle(req):
            if req.url.path in {"/lm", "/synth"}:
                import json

                spec = json.loads(req.content)
                self.assertEqual(spec["duration"], 240)
                if req.url.path == "/synth":
                    self.assertEqual(spec["lyrics"], "[Instrumental]")
                    self.assertEqual(spec["vocal_language"], "unknown")
                    self.assertEqual(spec["keyscale"], "C major")
                else:
                    self.assertEqual(spec["vocal_language"], "te")
                return httpx.Response(200, json={"id": req.url.path[1:]})
            if "result" not in req.url.params:
                return httpx.Response(200, json={"status": "done"})
            if req.url.params["id"] == "lm":
                return httpx.Response(
                    200, json=[{"lyrics": "[Verse]\nవెన్నెల", "caption": "folk"}]
                )
            body = (
                b"--abc\r\nContent-Type: audio/wav\r\n\r\n"
                + payload
                + b"\r\n--abc--\r\n"
            )
            return httpx.Response(
                200,
                content=body,
                headers={"Content-Type": "multipart/mixed; boundary=abc"},
            )

        with (
            tempfile.TemporaryDirectory() as folder,
            patch("songcraft.worker.mix_lead") as mix,
            TestClient(
                create_app(folder, lambda: engine_for(handle, NativeEngine))
            ) as api,
        ):

            def mix_fixture(backing, output, lyrics):
                self.assertIn("వెన్నెల", lyrics)
                output.write_bytes(backing.read_bytes())

            mix.side_effect = mix_fixture
            take = api.post(
                "/api/songs",
                json={"prompt": "Moonlit folk", "seconds": 240, "language": "te"},
            ).json()
            self.assertEqual(
                await_take(api, take["id"], "ready")["actual_seconds"], 240
            )
            mix.assert_called_once()

    def test_queue_limit_and_recovery(self):
        with tempfile.TemporaryDirectory() as folder:
            library = Library(Path(folder))
            for _ in range(12):
                library.create({"prompt": "hello"})
            with self.assertRaises(QueueFull):
                library.create({})
            first = library.next_job()
            library.update(first["id"], "rendering", remote_id="abc")
            self.assertEqual(Library(Path(folder)).next_job()["remote_id"], "abc")

    def test_dedicated_writer_uses_requested_brief_and_language(self):
        import json

        from songcraft.songwriter import write_lyrics

        def handle(req):
            payload = json.loads(req.content)
            self.assertIn("last train", payload["messages"][1]["content"])
            self.assertIn("Spanish", payload["messages"][1]["content"])
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"message": {"content": "[Verse]\n" + "El último tren\n" * 20}}
                    ]
                },
            )

        async def draft():
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handle)
            ) as client:
                return await write_lyrics(
                    client,
                    "http://writer",
                    {"prompt": "last train", "seconds": 30, "language": "es"},
                )

        lyrics = asyncio.run(draft())
        self.assertEqual(lyrics.count("El último tren"), 6)

    def test_reject_off_origin_download(self):
        with self.assertRaises(EngineError):
            asyncio.run(
                AceEngine.__new__(AceEngine).save(
                    "https://other.test/v1/audio", Path("unused")
                )
            )

    def test_reject_silent_audio(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "silent.wav"
            with wave.open(str(path), "wb") as out:
                out.setparams((1, 2, 8000, 0, "NONE", ""))
                out.writeframes(bytes(16000))
            with self.assertRaises(EngineError):
                verify_audio(path)
