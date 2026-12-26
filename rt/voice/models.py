"""Downloads the offline speech models, and loads the ones for the wake word.

Why they are not in the project: they take about 1 GB to download. Each is fetched once, the first
time it is needed, and kept outside the project folder.

Sources, checked 2026-12-26:
- https://alphacephei.com/vosk/models (Vosk model for the wake word, Apache 2.0)
- https://huggingface.co/Systran/faster-whisper-base (Whisper "base" for the wake word, MIT)
- https://huggingface.co/yashwork-byte/indic-conformer-600m-int8-onnx (Hindi and Gujarati, MIT). It is a
  smaller copy of https://huggingface.co/ai4bharat/indic-conformer-600m-multilingual by AI4Bharat.
- https://huggingface.co/parismitaglobalsolutions/indicconformer-sherpa-onnx (English, CC BY 4.0). It is
  a smaller copy of "stt_en_fastconformer_hybrid_large_pc" by NVIDIA.
"""

import ctypes
import functools
import hashlib
import os
import shutil
import threading
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

MODELS_FOLDER = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "RT" / "models"

# Reports progress: the model's name, and how much has arrived, from 0 to 1.
Progress = Callable[[str, float], None]

_VOSK = "https://alphacephei.com/vosk/models/"
# The long code fixes one exact version, so a later change to the page cannot change RT.
_WHISPER = (
    "https://huggingface.co/Systran/faster-whisper-base/resolve/ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66/"
)
_INDIAN = (
    "https://huggingface.co/yashwork-byte/indic-conformer-600m-int8-onnx/resolve/"
    "9c590ef62f537c30de47df62e525539938549f13/assets/"
)
_ENGLISH = (
    "https://huggingface.co/parismitaglobalsolutions/indicconformer-sherpa-onnx/resolve/"
    "9721eb71eea141fae0982cfcdb9dd2e3d4953c4a/en/"
)

# For each model: the files to download, with their size and SHA-256 fingerprint. A file that does
# not match is refused. The Vosk page publishes no fingerprints, so these were calculated from the
# copies we tested.
MODELS: dict[str, list[tuple[str, int, str]]] = {
    "vosk-en": [
        (
            _VOSK + "vosk-model-small-en-in-0.4.zip",
            37_573_330,
            "20663dcac4d5cb783a579c54d98339344a688e4ec6e1b4a4b059fd1235454cc7",
        )
    ],
    "whisper-base": [
        (
            _WHISPER + "config.json",
            2_309,
            "56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a",
        ),
        (
            _WHISPER + "model.bin",
            145_217_532,
            "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9",
        ),
        (
            _WHISPER + "tokenizer.json",
            2_203_239,
            "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
        ),
        (
            _WHISPER + "vocabulary.txt",
            459_861,
            "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
        ),
    ],
    "ears-in": [
        (
            _INDIAN + "encoder.onnx",
            652_623_111,
            "2c6804fa6bc7c8b7326f0aefa78fd26699412032d882a898542f95a51b52dfa0",
        ),
        (
            _INDIAN + "ctc_decoder.onnx",
            23_095_918,
            "9b79abea81daf271e77fcc0e24c9fb76f79e50323d771e1bb6049c972c18f6ea",
        ),
        (
            _INDIAN + "vocab.json",
            96_743,
            "eda380b3ba4507cb0850b6d0666298babe07eaf3f299b2d08f91db4b491a59bf",
        ),
    ],
    "ears-en": [
        (
            _ENGLISH + "model.int8.onnx",
            174_610_057,
            "28b9261a53028a7c99ff0799f44fb53f19c78b68cc4cf40637ac9c16cb1fbc6f",
        ),
        (
            _ENGLISH + "tokens.txt",
            11_433,
            "89c165b98df7af718ec0e872177279bfad4ade51331f1be92753c9583a1ef30d",
        ),
    ],
}
# What RT needs each one for, in words for the user.
NEEDED_TO = {
    "vosk-en": "listen for its wake word",
    "whisper-base": "be sure about its wake word",
    "ears-in": "understand Hindi and Gujarati",
    "ears-en": "understand English",
}

# Version 0.3 used these for Hindi and Gujarati. They heard real people badly, so they only fill the disk.
OLD_MODELS = ("vosk-hi", "vosk-gu")

MAX_UNPACKED = 1_000_000_000  # Bytes. The real one unpacks to 57 MB.

# One lock for each model, so two threads never fetch the same one twice. They are separate so that
# a slow download of one model cannot hold up another that is ready.
_LOCKS = {name: threading.RLock() for name in MODELS}


def ensure(name: str, progress: Progress | None = None) -> Path:
    """Return the folder of a model, downloading it first if needed."""
    with _LOCKS[name]:
        folder = MODELS_FOLDER / name
        # The folder only gets this name once it is complete, so its existence is enough.
        if folder.is_dir():
            return folder

        # Work in a separate folder that is always removed, so no half-finished model remains.
        work = MODELS_FOLDER / f"{name}.partial"
        shutil.rmtree(work, ignore_errors=True)
        try:
            ready = work / "ready"
            ready.mkdir(parents=True)
            total, done = sum(size for _, size, _ in MODELS[name]), 0
            for url, size, sha256 in MODELS[name]:
                file = ready / url.rsplit("/", 1)[1]

                def got(arrived: int, before: int = done) -> None:
                    """Report the progress of the whole model, not only of this file."""
                    if progress and before + arrived < total:  # It is complete only after the checks below.
                        progress(name, (before + arrived) / total)

                _download(url, file, size, sha256, got)
                done += size
                if file.suffix == ".zip":
                    unpack(file, work / "zip")
                    # Every Vosk zip holds one top folder. Its contents are the model.
                    (ready,) = (work / "zip").iterdir()
            _rename(ready, folder)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        if progress:
            progress(name, 1.0)
        return folder


def _download(url: str, file: Path, size: int, sha256: str, got: Callable[[int], None]) -> None:
    """Fetch one file over HTTPS and check that it is exactly the file we tested."""
    digest, arrived = hashlib.sha256(), 0
    with httpx.stream("GET", url, follow_redirects=True, timeout=30) as response:
        # Hugging Face forwards to its storage servers. Every step must stay encrypted.
        if any(step.url.scheme != "https" for step in [*response.history, response]):
            raise ValueError(f"Refused an unencrypted download of {file.name}")
        response.raise_for_status()
        with file.open("wb") as out:
            for chunk in response.iter_bytes(1 << 18):
                arrived += len(chunk)
                if arrived > size:  # Stop early instead of filling the disk.
                    break
                digest.update(chunk)
                out.write(chunk)
                got(arrived)
    if arrived != size or digest.hexdigest() != sha256:
        raise ValueError(f"{file.name} did not download correctly. Please try again.")


def unpack(archive: Path, folder: Path) -> None:
    """Unpack a zip, refusing any entry that would land outside the folder."""
    root = folder.resolve()
    with zipfile.ZipFile(archive) as zipped:
        entries = zipped.infolist()
        if sum(entry.file_size for entry in entries) > MAX_UNPACKED:
            raise ValueError(f"{archive.name} is too large when unpacked")
        # Check everything before writing anything.
        for entry in entries:
            if not (root / entry.filename).resolve().is_relative_to(root):
                raise ValueError(f"{archive.name} contains an unsafe path: {entry.filename!r}")
        zipped.extractall(root)


def _rename(source: Path, target: Path) -> None:
    """Rename a folder, waiting briefly if an antivirus scan is still holding a new file open."""
    for wait in (0.2, 0.5, 1, 2):
        try:
            source.replace(target)
            return
        except PermissionError:
            time.sleep(wait)
    source.replace(target)


def _plain_path(folder: Path) -> str:
    """Return a path Vosk can open.

    Vosk cannot open a path with Hindi or Gujarati letters, for example when the Windows user name
    is in Hindi. Windows usually keeps a second, short name in plain letters, which does work.
    """
    if str(folder).isascii():
        return str(folder)
    short = ctypes.create_unicode_buffer(1024)
    ctypes.windll.kernel32.GetShortPathNameW(str(folder), short, len(short))
    if not short.value or not short.value.isascii():
        raise RuntimeError(f"Offline speech needs a folder path in English letters, but it is {folder}")
    return short.value


def remove_old() -> None:
    """Delete models that RT no longer uses. Vosk may still hold one open, and then it goes next time."""
    for name in OLD_MODELS:
        shutil.rmtree(MODELS_FOLDER / name, ignore_errors=True)


def vosk_model(progress: Progress | None = None) -> Any:
    """Return the Vosk model that listens for the wake word, loading it only once."""
    with _LOCKS["vosk-en"]:
        return _load_vosk(_plain_path(ensure("vosk-en", progress)))


@functools.cache
def _load_vosk(path: str) -> Any:
    """Read a Vosk model into memory."""
    import vosk

    vosk.SetLogLevel(-1)  # Its messages are for its developers.
    return vosk.Model(path)


def whisper_model(progress: Progress | None = None) -> Any:
    """Return the Whisper "base" model, loading it only once."""
    with _LOCKS["whisper-base"]:
        return _load_whisper(str(ensure("whisper-base", progress)))


@functools.cache
def _load_whisper(path: str) -> Any:
    """Read the Whisper model into memory."""
    from faster_whisper import WhisperModel

    # Four threads at most, so checking a wake word does not slow down the user's other programs.
    threads = min(4, os.cpu_count() or 1)
    return WhisperModel(path, device="cpu", compute_type="int8", cpu_threads=threads)
