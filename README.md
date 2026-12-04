# Songcraft

A single-user recording studio for turning a short description into a song with vocals and accompaniment. Choose a duration from 30 seconds to 4 minutes and one of 50 vocal languages, preview and edit lyrics, or generate an instrumental. Every take has a persistent library entry and a downloadable WAV. Variations keep the original take.

**[Listen to Last Train Home](examples/last-train-home.wav)**, a 30-second vocal take generated on a Core i5-1235U laptop with 16 GB RAM. The prompt requested warm acoustic indie-pop, fingerpicked guitar and a hopeful English chorus about catching the last train home. The measured prompt-to-file time was 207 seconds. The browser played and downloaded the stereo 48 kHz WAV. A local transcription recovered several written verse lines; it did not identify the chorus. Short drafts are capped by duration to help lyrics fit the audio.

## Run on Windows

Requires 64-bit Windows, Python 3.12, Node.js 22, npm, and about 6 GB free for the native engines, models and studio dependencies. The first launch downloads approximately 4.4 GB of model weights. Open two PowerShell terminals in the repository root.

**Terminal 1 — generation engine**

```powershell
.\scripts\start-engine.ps1
```

**Terminal 2 — studio**

```powershell
.\scripts\start-studio.ps1
```

Open **http://127.0.0.1:8091**, enter a song prompt and select **Generate song**. For a lyric revision, select **Preview lyrics**, open the draft, choose **Edit lyrics in composer**, and generate the revised take. For a full-length song, choose **3 min**, **3 min 30 sec**, or **4 min** and select **Song language**. You can write the prompt in a different language. For Telugu vocal takes, the studio preserves Telugu-script lines, translates English lines locally, and checks every sung line before preview or rendering. This also applies when revisiting an older draft. Preview the lyrics to edit the translation. The first translation downloads the pinned CPU model (about 83 MB) into `.runtime/telugu/`. See the [translation model card](https://huggingface.co/Helsinki-NLP/opus-mt-en-dra). Long CPU renders can take tens of minutes. Background jobs continue when the browser closes. Local tracks and SQLite metadata live under `data/`. Close either terminal with Ctrl+C.

The local songwriter runs Qwen2.5-1.5B-Instruct through llama.cpp on port 8086. It writes a verse and chorus around the prompt. The [acestep.cpp runtime](https://github.com/ServeurpersoCom/acestep.cpp/tree/973517be024ff8b6bbd50e0adc9e308ab2ed71b3) renders those lyrics with a quantized Turbo diffusion model, text encoder and audio decoder. The compact music language model is available as an alternative planner when the writer URL is explicitly set to an empty string. Runtime and model files are fetched from their publishers and checksum-verified on startup. The exact sources and hashes are in [the runtime manifest](scripts/runtime.json). Generation quality and timing depend on the model, language, hardware, and prompt.

## Telugu vocal engine

Telugu takes render an instrumental with ACE-Step and a separate local melodic lead from the validated Telugu lyric sheet. The studio uses Piper with the Padmavathi voice, reshapes each phrase with Praat pitch-synchronous resynthesis, and mixes the lead above the accompaniment. The voice model downloads on first use (about 64 MB). Existing recordings keep their original audio. Use **Generate variation** to render an older take with the Telugu voice.

The [Padmavathi voice](https://huggingface.co/rhasspy/piper-voices/blob/9642c3d66c983be64ac78d7c95eaa30aee17f638/te/te_IN/padmavathi/medium/MODEL_CARD) was trained by PravalX on [AI4Bharat IndicVoices-R](https://huggingface.co/datasets/ai4bharat/indicvoices_r), credited under CC BY 4.0. Songcraft changes pitch and timing and mixes the synthesized output with generated music.

## Use a cloud GPU

Keep Songcraft on the laptop and run the official [ACE-Step API server](https://github.com/ACE-Music/ACE-Step-1.5/tree/ca1e85fe9430179831e6bc6be790c332190a3866) on a GPU host. Use a release with `/v1/create_sample`, `/release_task`, `/query_result`, and `/v1/audio`. Enable the language model with `ACESTEP_INIT_LLM=true`. Follow the upstream installation guide for your GPU. Expose the engine over an authenticated HTTPS endpoint or an SSH tunnel.

In the studio terminal, set the engine configuration before starting the app:

```powershell
$env:ACE_PROVIDER = 'official'
$env:ACE_URL = 'http://127.0.0.1:8001' # local end of SSH tunnel
# Set ACE_API_KEY here if the engine requires an API key.
.\scripts\start-studio.ps1
```

The private engine receives the prompt and lyrics and returns audio. The key stays in the Python process. For a remote native server, use `ACE_PROVIDER=native` and point `ACE_URL` at its tunnel. Change providers between jobs.

## Structure and job lifecycle

- `web/src/` — React composer, lyric editor, audio player and paginated library.
- `songcraft/app.py` — FastAPI routes, request validation, static frontend and startup.
- `songcraft/store.py` — SQLite-backed jobs with a bounded submission queue.
- `songcraft/worker.py` — one worker per library; plans, renders, validates and atomically publishes WAV files.
- `songcraft/native.py` and `engine.py` — native CPU and official HTTP adapters.
- `scripts/` — Windows launchers and checksum-pinned runtime assets.
- `tests/` — provider contracts, queue boundaries, audio validation and persistence.

A generation goes through **queued → planning → rendering → verifying → ready**. A lyric preview ends at **draft**. The renderer uses the selected duration and approved lyrics. The verifier decodes the WAV and checks duration and signal before publishing it. A failed take retains its prompt for retry. A worker restart resumes known engine task IDs while the engine retains them. A crash during remote submission can leave an orphaned engine job. A file lock prevents two studio workers from writing the same library.

## Development

From the repository root:

```sh
python -m venv .venv
# Activate the virtual environment first.
python -m pip install -r requirements.txt
npm ci --prefix web
npm run build --prefix web
python -m unittest discover -s tests -v
python -m uvicorn songcraft.app:app --host 127.0.0.1 --port 8091
```

The API docs are at `/docs`. Set `SONGCRAFT_DATA` to choose another library directory. Serve the app on loopback for the intended single-user setup. The CI suite runs with simulated provider responses and the real WAV decoder. A hardware acceptance run requires one of the supported engines.
