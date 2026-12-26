"""Tests that model downloads are checked, unpacked safely, and never left half finished."""

import hashlib
import io
import zipfile

import httpx
import pytest

from rt.voice import models


def make_zip(entries):
    """Build a zip file in memory from names and contents."""
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w") as zipped:
        for name, content in entries.items():
            zipped.writestr(name, content)
    return file.getvalue()


@pytest.fixture
def offer(monkeypatch, tmp_path):
    """Replace the internet with one downloadable model. Returns a function that sets it up."""
    monkeypatch.setattr(models, "MODELS_FOLDER", tmp_path / "models")
    monkeypatch.setattr(models.time, "sleep", lambda seconds: None)

    def set_up(content, url="https://example.test/thing.zip", sha256=None, redirect=None):
        """Offer some bytes at an address, optionally with a wrong fingerprint or a redirect."""
        requests = []

        def answer(transport, request):
            """Act as the web server."""
            requests.append(str(request.url))
            if redirect and str(request.url) == url:
                return httpx.Response(302, headers={"location": redirect})
            return httpx.Response(200, content=content)

        monkeypatch.setattr(httpx.HTTPTransport, "handle_request", answer)
        fingerprint = sha256 or hashlib.sha256(content).hexdigest()
        monkeypatch.setitem(models.MODELS, "thing", [(url, len(content), fingerprint)])
        monkeypatch.setitem(models._LOCKS, "thing", models.threading.RLock())
        return requests

    return set_up


def test_download_unpacks_once_and_reports_progress(offer):
    """The model is fetched the first time only, and progress ends at 100%."""
    requests, seen = offer(make_zip({"top/am/model": "x" * 1000})), []
    folder = models.ensure("thing", lambda name, part: seen.append((name, part)))
    assert (folder / "am" / "model").read_text() == "x" * 1000
    assert seen[-1] == ("thing", 1.0)
    assert models.ensure("thing") == folder and len(requests) == 1


def test_damaged_download_leaves_nothing_behind(offer):
    """A file that is not the one we tested is refused and removed, so the next try starts clean."""
    offer(make_zip({"top/model": "x"}), sha256="0" * 64)
    with pytest.raises(ValueError, match="did not download correctly"):
        models.ensure("thing")
    assert list(models.MODELS_FOLDER.iterdir()) == []


def test_unencrypted_redirect_is_refused(offer):
    """A download may not be passed on to an address without encryption."""
    offer(make_zip({"top/model": "x"}), redirect="http://example.test/thing.zip")
    with pytest.raises(ValueError, match="unencrypted"):
        models.ensure("thing")


@pytest.mark.parametrize(
    "name", ["../evil.txt", "top/../../evil.txt", "/evil.txt", "C:/evil.txt", "..\\evil.txt"]
)
def test_zip_cannot_write_outside_its_folder(tmp_path, name):
    """One bad path stops the whole archive before anything is written."""
    archive = tmp_path / "bad.zip"
    archive.write_bytes(make_zip({"top/good": "x", name: "x"}))
    with pytest.raises(ValueError, match="unsafe path"):
        models.unpack(archive, tmp_path / "out")
    assert not (tmp_path / "evil.txt").exists() and not (tmp_path / "out" / "top").exists()


def test_huge_zip_is_refused(tmp_path, monkeypatch):
    """A small zip that unpacks to an enormous size cannot fill the disk."""
    monkeypatch.setattr(models, "MAX_UNPACKED", 10)
    archive = tmp_path / "big.zip"
    archive.write_bytes(make_zip({"top/file": "x" * 11}))
    with pytest.raises(ValueError, match="too large"):
        models.unpack(archive, tmp_path / "out")


def test_several_files_make_one_model(offer, monkeypatch):
    """The bigger models are single files and no zip. The progress counts all of them together."""
    offer(b"12345678")
    one, seen = models.MODELS["thing"][0], []
    files = [("https://example.test/a.onnx", *one[1:]), ("https://example.test/b.json", *one[1:])]
    monkeypatch.setitem(models.MODELS, "thing", files)
    folder = models.ensure("thing", lambda name, part: seen.append(part))
    assert sorted(file.name for file in folder.iterdir()) == ["a.onnx", "b.json"]
    assert seen == sorted(seen) and seen[0] == 0.5 and seen[-1] == 1


def test_models_of_an_older_version_are_removed(offer):
    """They would fill the disk for nothing. Everything else stays."""
    for name in ("vosk-hi", "vosk-gu", "ears-in"):
        (models.MODELS_FOLDER / name).mkdir(parents=True)
    models.remove_old()
    assert [folder.name for folder in models.MODELS_FOLDER.iterdir()] == ["ears-in"]
