"""Render a Telugu lead from the lyric sheet and mix it over an instrumental."""

import math
from functools import lru_cache
from pathlib import Path

import numpy as np
import soundfile as sf

from .engine import EngineError
from .telugu import telugu_line

VOICE = "te_IN-padmavathi-medium.onnx"
REVISION = "9642c3d66c983be64ac78d7c95eaa30aee17f638"
# MIDI notes in C major. Alternate phrases resolve to the tonic.
MELODIES = (
    (60, 64, 67, 65, 64),
    (64, 65, 69, 67, 64),
    (67, 69, 72, 71, 67),
    (65, 64, 62, 60, 60),
)


@lru_cache(maxsize=1)
def load_voice():
    from huggingface_hub import hf_hub_download
    from piper_tts import PiperVoice

    root = Path(__file__).resolve().parents[1] / ".runtime" / "telugu-voice"

    def asset(name):
        if (root / name).is_file():
            return root / name
        return hf_hub_download(
            "rhasspy/piper-voices",
            "te/te_IN/padmavathi/medium/" + name,
            revision=REVISION,
        )

    return PiperVoice.load(asset(VOICE), asset(VOICE + ".json"))


def melodic_phrase(voice, line, notes, seconds, rate):
    import parselmouth
    from parselmouth.praat import call
    from scipy.signal import resample_poly

    chunks = list(voice.synthesize(line))
    if not chunks:
        raise EngineError("The Telugu voice could not pronounce a lyric line.")
    source_rate = chunks[0].sample_rate
    samples = np.concatenate([chunk.audio_float_array for chunk in chunks])
    sound = parselmouth.Sound(samples, sampling_frequency=source_rate)
    length_factor = min(1.5, seconds / sound.duration)
    if length_factor < 0.55:
        raise EngineError(
            "These Telugu lyrics are too long for the selected duration. Shorten the lines or choose a longer song."
        )
    sound = call(sound, "Lengthen (overlap-add)", 80, 550, length_factor)
    manipulation = call(sound, "To Manipulation", 0.01, 80, 550)
    pitch = call(manipulation, "Extract pitch tier")
    call(pitch, "Remove points between", 0, sound.duration)
    for i, note in enumerate(notes):
        hz = 440 * 2 ** ((note - 69) / 12)
        call(pitch, "Add point", sound.duration * (i + 0.08) / len(notes), hz)
        call(pitch, "Add point", sound.duration * (i + 0.88) / len(notes), hz)
    call([pitch, manipulation], "Replace pitch tier")
    vocal = call(manipulation, "Get resynthesis (overlap-add)").values[0]
    divisor = math.gcd(rate, source_rate)
    return resample_poly(vocal, rate // divisor, source_rate // divisor).astype(
        "float32"
    )


def mix_lead(backing_path, output_path, lyrics):
    lines = [line.strip() for line in lyrics.splitlines() if telugu_line(line)]
    if not lines:
        raise EngineError("No Telugu vocal lines were available.")
    voice = load_voice()
    with (
        sf.SoundFile(backing_path) as backing,
        sf.SoundFile(
            output_path,
            "w",
            samplerate=backing.samplerate,
            channels=backing.channels,
            format="WAV",
            subtype="PCM_16",
        ) as output,
    ):
        rate = backing.samplerate
        weights = np.array([max(8, len(line)) for line in lines], dtype=float)
        boundaries = np.rint(
            np.cumsum(weights) / weights.sum() * backing.frames
        ).astype(int)
        for i, (line, end) in enumerate(zip(lines, boundaries, strict=True)):
            count = int(end) - backing.tell()
            audio = backing.read(count, dtype="float32", always_2d=True)
            lead = melodic_phrase(
                voice, line, MELODIES[i % len(MELODIES)], 0.9 * count / rate, rate
            )
            start = min(round(rate * 0.18), count // 25)
            lead = lead[: count - start]
            if not len(lead) or np.max(np.abs(lead)) < 0.0001:
                raise EngineError("The Telugu voice produced an empty phrase.")
            lead *= 0.75 / max(0.05, np.max(np.abs(lead)))
            audio *= 0.37
            audio[start : start + len(lead)] += lead[:, None]
            output.write(audio / max(1, np.max(np.abs(audio)) / 0.97))
