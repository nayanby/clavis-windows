"""Offline narration: the Kitten voice, what it has said, and how it is fetched.

Reading a note aloud is done entirely on this machine. The voice is a small
neural model run by sherpa-onnx on the CPU, so nothing is sent anywhere and
nothing is paid for per sentence. It arrives once - a 44 MB archive, checked
against a published SHA-256 - and after that a note can be heard offline.

What is kept here is the voice itself and the WAVs it has already produced. A
sentence is hashed with the voice, speaker and rate that spoke it, so the same
sentence at the same settings is synthesised once and replayed from disk on
every later Listen. Audio lives under %LOCALAPPDATA% for the same reason the
WebView2 profile does: a chapter read aloud is megabytes of regenerable bytes
that are not worth syncing through OneDrive.
"""

from __future__ import annotations

import array
import hashlib
import logging
import os
import re
import shutil
import sys
import tarfile
import threading
import unicodedata
import urllib.request
import uuid
import wave
from pathlib import Path

from . import paths

log = logging.getLogger("cnl_desktop.speech")

# The voice, the archive it comes in, and the digest the archive must have. The
# release is the KittenTTS v0.8 "micro" English model published by the
# sherpa-onnx project (Apache-2.0, as is sherpa-onnx itself).
VOICE = "kitten-micro-en-v0_8"
VOICE_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
    f"tts-models/{VOICE}.tar.bz2"
)
VOICE_SHA = "85faaea7511ca9d1d2f251fed0a4553bdf0d1ee046102fa60ddd8046c751f76f"

# Speaker ids are rows of the model's own voice table. The numbers on the left
# are what the app shows and stores; the numbers on the right are the sids the
# model answers to. They differ because the labels were chosen by ear from the
# rows this model ships, not from their order.
SPEAKERS = [
    {"id": 1, "label": "Original voice"},
    {"id": 0, "label": "Hugo · male"},
    {"id": 2, "label": "Deep male"},
]
SPEAKER_IDS = {1: 0, 0: 4, 2: 2}

# One request. The app speaks a sentence at a time, so anything approaching this
# is a client bug rather than a note.
MAX_TEXT = 4000
# A fast narration rate is still about 40 characters a second; 120s is the point
# past which a clip is not a sentence.
MAX_SECONDS = 120

_DOWNLOAD_LIMIT = 120 * 1024 * 1024
_ARCHIVE_LIMIT = 400 * 1024 * 1024
_AUDIO_LIMIT = 512 * 1024 * 1024

_MODEL_FILES = ("model.onnx", "voices.bin", "tokens.txt")
_CLIP_NAME = re.compile(r"^[a-f0-9]{40}\.wav$")

# Titles and chapter numbers are spoken rather than spelled. A note is written
# for the eye: "Dr." would otherwise be read as the word "dr", and "Chapter 12"
# as "chapter one two".
_TITLES = (("Mrs", "Missus"), ("Mr", "Mister"), ("Dr", "Doctor"), ("Prof", "Professor"), ("Ms", "Miz"))
_SMALL = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen"
).split()
_TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")

_LOCK = threading.RLock()
_ENGINE_LOCK = threading.Lock()
_SPEAK_LOCK = threading.Lock()


class SpeechError(RuntimeError):
    """A refusal whose message is safe to show the user."""


# ---- text for the ear ---------------------------------------------------------


def _clean(value) -> str:
    text = str(value or "").replace("\u00ad", "")
    text = re.sub(r"(?<=[^\W\d_])-\r?\n(?=[^\W\d_])", "", text)
    text = re.sub(r"[\t\v\f ]+", " ", text)
    text = re.sub(r" *\r?\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)
    return text.strip()


def _roman(value: str) -> int | None:
    if not re.fullmatch(r"M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})", value):
        return None
    total = previous = 0
    for letter in reversed(value):
        current = (1, 5, 10, 50, 100, 500, 1000)["IVXLCDM".index(letter)]
        total += -current if current < previous else current
        previous = current
    return total


def _number_words(value: int) -> str:
    if value < 20:
        return _SMALL[value]
    if value < 100:
        return _TENS[value // 10] + ("" if value % 10 == 0 else " " + _SMALL[value % 10])
    if value < 1000:
        return _SMALL[value // 100] + " hundred" + (
            "" if value % 100 == 0 else " " + _number_words(value % 100)
        )
    return _SMALL[value // 1000] + " thousand" + (
        "" if value % 1000 == 0 else " " + _number_words(value % 1000)
    )


def spoken(value) -> str:
    """The same sentence, written the way an English voice can read it."""
    text = unicodedata.normalize("NFKC", _clean(value)).replace("\u00a0", " ")
    for title, replacement in _TITLES:
        text = re.sub(r"\b" + title + r"\.(?=\s)", replacement, text, flags=re.I)

    def announce(match):
        label, number = match.group(1), match.group(2)
        count = int(number) if number.isdigit() else _roman(number)
        if count is None or not 0 <= count < 4000:
            return match.group(0)
        return label.capitalize() + " " + _number_words(count)

    return re.sub(r"\b(chapter|book|part)\s+([IVXLCDM]+|\d+)\b(?!\.\d)", announce, text, flags=re.I)


# ---- where the voice and its clips live --------------------------------------


def _root() -> Path:
    return paths.speech_dir()


def voice_root() -> Path:
    return _root() / "voice" / VOICE


def audio_dir() -> Path:
    path = _root() / "audio"
    path.mkdir(parents=True, exist_ok=True)
    return path


def installed() -> bool:
    root = voice_root()
    return all((root / name).is_file() for name in _MODEL_FILES) and (
        root / "espeak-ng-data" / "phondata"
    ).is_file()


def clip_path(name) -> Path:
    """One cached WAV by name, refusing anything that is not one of ours."""
    name = str(name or "")
    if not _CLIP_NAME.fullmatch(name):
        raise SpeechError("That is not a speech clip.")
    return audio_dir() / name


# ---- status and the voice download ------------------------------------------


_state = {"downloading": False, "progress": 0, "error": ""}


def status() -> dict:
    with _LOCK:
        state = dict(_state)
    return {
        "installed": installed(),
        "downloading": state["downloading"],
        "progress": state["progress"],
        "error": state["error"],
        "speakers": SPEAKERS,
    }


def download() -> dict:
    if installed():
        return status()
    with _LOCK:
        if _state["downloading"]:
            return status()
        _state.update(downloading=True, progress=0, error="")
    threading.Thread(target=_download, daemon=True, name="cnl-speech-voice").start()
    return status()


def _download() -> None:
    work = _root()
    archive = work / f"{VOICE}.download"
    stage = work / f"stage-{uuid.uuid4().hex}"
    try:
        total = 0
        digest = hashlib.sha256()
        request = urllib.request.Request(
            VOICE_URL, headers={"User-Agent": "ClinicalNotesDesktop/1.0 offline voice"}
        )
        with urllib.request.urlopen(request, timeout=90) as response:
            length = int(response.headers.get("content-length") or 0)
            with open(archive, "wb") as handle:
                while True:
                    block = response.read(262144)
                    if not block:
                        break
                    total += len(block)
                    if total > _DOWNLOAD_LIMIT:
                        raise SpeechError("The voice download was larger than expected.")
                    digest.update(block)
                    handle.write(block)
                    if length:
                        with _LOCK:
                            _state["progress"] = min(99, int(total * 100 / length))

        if digest.hexdigest() != VOICE_SHA:
            raise SpeechError("The voice download did not match the published checksum.")

        stage.mkdir(parents=True, exist_ok=True)
        with tarfile.open(archive, "r:bz2") as tar:
            members = tar.getmembers()
            if len(members) > 4000 or sum(m.size for m in members) > _ARCHIVE_LIMIT:
                raise SpeechError("The voice archive was larger than expected.")
            for member in members:
                name = member.name.replace("\\", "/")
                if name != VOICE and not name.startswith(VOICE + "/"):
                    raise SpeechError("The voice archive had an unexpected layout.")
                if not (member.isfile() or member.isdir()):
                    raise SpeechError("The voice archive had an unexpected layout.")
            tar.extractall(stage, filter="data")

        source = stage / VOICE
        if not (source / "model.onnx").is_file():
            raise SpeechError("The voice archive did not contain the model.")

        target = voice_root()
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and not installed():
            shutil.rmtree(target, ignore_errors=True)
        if not target.exists():
            os.replace(source, target)
        with _LOCK:
            _state.update(downloading=False, progress=100, error="")
        log.info("offline voice installed at %s", target)
    except Exception as error:
        log.exception("voice download")
        with _LOCK:
            _state.update(
                downloading=False,
                progress=0,
                error=str(error) or "The voice download failed.",
            )
    finally:
        try:
            archive.unlink()
        except OSError:
            pass
        shutil.rmtree(stage, ignore_errors=True)


# ---- synthesis ---------------------------------------------------------------


def _load_engine():
    if not installed():
        raise SpeechError("Download the offline voice before listening.")
    try:
        import sherpa_onnx
    except ImportError:
        log.exception("sherpa-onnx is missing")
        raise SpeechError(
            "The offline voice is not available in this build. Reinstall the app."
        ) from None

    root = voice_root()
    config = sherpa_onnx.OfflineTtsConfig(
        model=sherpa_onnx.OfflineTtsModelConfig(
            kitten=sherpa_onnx.OfflineTtsKittenModelConfig(
                model=str(root / "model.onnx"),
                voices=str(root / "voices.bin"),
                tokens=str(root / "tokens.txt"),
                data_dir=str(root / "espeak-ng-data"),
            ),
            num_threads=4,
        ),
        max_num_sentences=1,
        silence_scale=1.5,
    )
    engine = sherpa_onnx.OfflineTts(config)
    return engine, int(engine.sample_rate) or 24000


_engine = None
_engine_rate = 24000


def _engine_for_use():
    global _engine, _engine_rate
    with _ENGINE_LOCK:
        if _engine is None:
            _engine, _engine_rate = _load_engine()
            log.info("offline voice loaded at %d Hz", _engine_rate)
        return _engine, _engine_rate


def close() -> None:
    global _engine
    with _ENGINE_LOCK:
        _engine = None


def _write_wav(path: Path, samples, rate: int) -> None:
    frames = array.array(
        "h",
        (int(round(max(-1.0, min(1.0, float(value))) * 32767)) for value in samples),
    )
    if sys.byteorder == "big":
        frames.byteswap()
    tmp = path.with_suffix(".wav.tmp")
    with wave.open(str(tmp), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(frames.tobytes())
    os.replace(tmp, path)


def speak(text, rate=1.0, speaker=1) -> dict:
    """Speak one sentence and return the clip that holds it.

    A repeat of the same sentence at the same settings is answered from disk, so
    resuming, re-reading a paragraph or changing only the sentence order costs no
    synthesis at all.
    """
    prepared = spoken(text)
    if not prepared:
        raise SpeechError("There is no text to read at this point.")
    if len(prepared) > MAX_TEXT:
        raise SpeechError("That is too much text to read at once.")

    try:
        rate = float(rate or 1.0)
    except (TypeError, ValueError):
        rate = 1.0
    rate = max(0.5, min(2.5, rate))

    try:
        speaker = int(speaker or 0)
    except (TypeError, ValueError):
        speaker = 1
    if speaker not in SPEAKER_IDS:
        speaker = 1
    sid = SPEAKER_IDS[speaker]

    key = hashlib.sha1(
        f"{VOICE}|{sid}|{rate:.2f}|{prepared}".encode("utf-8")
    ).hexdigest()
    path = audio_dir() / f"{key}.wav"
    cached = path.is_file()

    if not cached:
        engine, sample_rate = _engine_for_use()
        with _SPEAK_LOCK:
            if not path.is_file():
                samples = engine.generate(prepared, sid=sid, speed=rate).samples
                if not len(samples) or not any(abs(value) > 0.002 for value in samples):
                    raise SpeechError("The offline voice returned no audio. Try again.")
                _write_wav(path, samples, sample_rate)
                _prune()

    seconds = max(0.05, (path.stat().st_size - 44) / 2 / _engine_rate)
    if seconds > MAX_SECONDS:
        raise SpeechError("That sentence is too long to read in one piece.")
    return {"name": path.name, "seconds": round(seconds, 3), "cached": cached}


def _prune() -> None:
    """Keep the clip cache under its ceiling, oldest first."""
    files = []
    total = 0
    for file in audio_dir().glob("*.wav"):
        try:
            stat = file.stat()
        except OSError:
            continue
        files.append((stat.st_mtime, stat.st_size, file))
        total += stat.st_size
    if total <= _AUDIO_LIMIT:
        return
    for _, size, file in sorted(files):
        try:
            file.unlink()
        except OSError:
            continue
        total -= size
        if total <= _AUDIO_LIMIT * 0.75:
            break
