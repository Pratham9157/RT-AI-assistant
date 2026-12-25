"""Downloads and loads the offline speech models.

Why they are not in the project: they take about 340 MB to download. Each is fetched once, the
first time it is needed, and kept outside the project folder.

Sources, checked 2026-12-25:
- https://alphacephei.com/vosk/models (Vosk models, Apache 2.0)
- https://huggingface.co/Systran/faster-whisper-base (Whisper "base", MIT)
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
    "vosk-hi": [
        (
            _VOSK + "vosk-model-small-hi-0.22.zip",
            44_458_845,
            "7c50a10866889f0ac21d912c20537a055a597ed09fc1d3e5bcd798f9f0017e48",
        )
    ],
    "vosk-gu": [
        (
            _VOSK + "vosk-model-small-gu-0.42.zip",
            108_054_987,
            "e87b7055e52b38a493a8308cf815b6fc05b9a89ef8aee18b4cbc2867cfc5f42a",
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
}

MAX_UNPACKED = 1_000_000_000  # Bytes. The largest real model unpacks to 350 MB.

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
                    if progress:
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


def vosk_model(language: str, progress: Progress | None = None) -> Any:
    """Return the Vosk model for "en", "hi" or "gu", loading it only once."""
    name = f"vosk-{language}"
    with _LOCKS[name]:
        return _load_vosk(_plain_path(ensure(name, progress)))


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
