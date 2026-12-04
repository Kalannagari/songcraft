"""Prepare Telugu-script vocal lines before ACE-Step receives a take."""

import re
from functools import lru_cache
from pathlib import Path

from .engine import EngineError

MODEL = "manancode/opus-mt-en-dra-ctranslate2-android"
REVISION = "82f9dc5223506d0ca4f87d0cd6ba03478c2748d6"
FILES = [
    "model.bin",
    "config.json",
    "shared_vocabulary.json",
    "source.spm",
    "target.spm",
]
SECTION = re.compile(
    r"(?:verse|chorus|pre[- ]chorus|bridge|intro|outro|hook|refrain|instrumental)(?:\s+\d+)?",
    re.I,
)


def telugu_line(line):
    letters = [ch for ch in line if ch.isalpha()]
    return bool(letters) and all("\u0c00" <= ch <= "\u0c7f" for ch in letters)


@lru_cache(maxsize=1)
def models():
    import ctranslate2
    import sentencepiece as sp
    from huggingface_hub import snapshot_download

    root = Path(__file__).resolve().parents[1] / ".runtime" / "telugu"
    if not all((root / name).is_file() for name in FILES):
        snapshot_download(
            MODEL, revision=REVISION, allow_patterns=FILES, local_dir=root
        )
    return (
        ctranslate2.Translator(
            str(root), device="cpu", compute_type="int8", intra_threads=2
        ),
        sp.SentencePieceProcessor(model_file=str(root / "source.spm")),
        sp.SentencePieceProcessor(model_file=str(root / "target.spm")),
    )


def translate_lines(lines):
    translator, source, target = models()
    tokens = [[">>tel<<", *source.encode(line, out_type=str), "</s>"] for line in lines]
    results = translator.translate_batch(tokens, beam_size=4, max_batch_size=8)
    return [target.decode(result.hypotheses[0]).strip() for result in results]


def prepare_lyrics(text):
    lines = []
    for raw in text.strip().splitlines():
        heading, separator, rest = raw.partition(":")
        label = heading.strip("*#[]() ")
        if separator and rest.strip() and SECTION.fullmatch(label):
            lines.extend([f"[{label}]", rest.strip()])
        else:
            lines.append(raw)
    pending = []
    sung = []
    for index, line in enumerate(lines):
        line = line.strip()
        label = line.strip("*#:[]() ").strip()
        if not line:
            continue
        if SECTION.fullmatch(label):
            lines[index] = f"[{label}]"
            continue
        sung.append(index)
        if not telugu_line(line):
            pending.append(index)
    if pending:
        try:
            translated = translate_lines([lines[i] for i in pending])
        except Exception as exc:
            raise EngineError(
                "Telugu lyric translation is unavailable. Check the model download or enter lyrics in Telugu script."
            ) from exc
        for index, line in zip(pending, translated, strict=True):
            lines[index] = line
    if not sung or not all(telugu_line(lines[i]) for i in sung):
        raise EngineError(
            "Some lines could not be written in Telugu. Edit the lyrics in Telugu script and retry."
        )
    return "\n".join(lines)
