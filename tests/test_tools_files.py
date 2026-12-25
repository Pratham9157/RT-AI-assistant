"""Tests that file actions work, and that no path can escape the user's home folder.

Every test uses a temporary folder as a fake home, so the owner's files are never touched.
"""

import _winapi
import ctypes
import os

import pytest

from rt.tools import files


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Build a fake home folder, and replace opening and deleting with a list of what was asked."""
    fake = tmp_path / "home"
    for name in ("Desktop", "Documents", "Downloads", "AppData/Roaming", ".ssh"):
        (fake / name).mkdir(parents=True)
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside" / "secret.txt").write_text("secret")
    (fake / "AppData" / "token.txt").write_text("secret")
    (fake / ".ssh" / "id.txt").write_text("secret")
    (fake / "Documents" / "notes.txt").write_text("hello")

    monkeypatch.setenv("USERPROFILE", str(fake))
    monkeypatch.delenv("OneDrive", raising=False)
    monkeypatch.setattr(files, "RT_FOLDER", fake / "Desktop" / "code" / "RT")
    return fake.resolve()


@pytest.fixture(autouse=True)
def calls(monkeypatch):
    """Record files that would be opened or sent to the Recycle Bin."""
    log = []
    monkeypatch.setattr(os, "startfile", lambda *args: log.append(("open", *map(str, args))))
    monkeypatch.setattr(files, "send2trash", lambda path: log.append(("bin", path)))
    monkeypatch.setattr(files, "_check_recycle_bin", lambda path: None)
    return log


# Every action that takes one path, with anything else it needs.
ONE_PATH = [
    files.list_folder,
    files.read_document,
    files.open_file,
    files.create_file,
    files.create_folder,
    files.delete_file,
    files.preview_organise_folder,
    files.organise_folder,
    lambda path: files.find_files(folder=path),
    lambda path: files.move_or_rename(path, "Desktop/x.txt"),
    lambda path: files.move_or_rename("Documents/notes.txt", path),
    lambda path: files.copy_file(path, "Desktop/x.txt"),
    lambda path: files.copy_file("Documents/notes.txt", path),
]

ATTACKS = [
    "../outside/secret.txt",
    "Documents/../../outside/secret.txt",
    "C:/Windows/System32/drivers/etc/hosts",
    "\\Windows\\win.ini",
    "C:notes.txt",
    "\\\\server\\share\\a.txt",
    "//server/share/a.txt",
    "\\\\?\\C:\\Windows\\win.ini",
    "\\\\.\\PhysicalDrive0",
    "AppData/token.txt",
    "appdata/Roaming/new.txt",
    "Documents/../AppData/token.txt",
    ".ssh/id.txt",
    "Documents/PowerShell/profile.txt",
    "CON",
    "Documents/nul.txt",
    "Documents/COM1 .txt",
    "Documents/notes.txt:hidden",
    "Documents/notes.txt::$DATA",
    "Documents/*.txt",
    "Documents/notes.tx?",
    "Documents/notes.txt.",
    "Documents/notes.txt ./x",
    "Documents/...",
    "Documents/a\0.txt",
    "Documents/a\n.txt",
    "Documents/\u202etxt.exe",
    "   ",
]


@pytest.mark.parametrize("attack", ATTACKS)
def test_no_action_accepts_a_dangerous_path(attack, home, calls):
    """Paths outside the home folder, private folders and odd names are refused everywhere."""
    before = sorted(home.parent.rglob("*"))
    for action in (files.safe_path, *ONE_PATH):
        with pytest.raises((ValueError, OSError)):
            action(attack)
    assert calls == [] and sorted(home.parent.rglob("*")) == before


def test_junctions_cannot_lead_out_or_to_private_folders(home, calls):
    """A folder that secretly leads elsewhere is followed before it is checked."""
    _winapi.CreateJunction(str(home.parent / "outside"), str(home / "Documents" / "exit"))
    _winapi.CreateJunction(str(home / "AppData"), str(home / "Documents" / "data"))
    for path in ("Documents/exit/secret.txt", "Documents/data/token.txt", "Documents/exit/new.txt"):
        for action in ONE_PATH:
            with pytest.raises((ValueError, OSError)):
                action(path)
    assert files.find_files("secret") == files.find_files("token") == "Nothing found."
    assert calls == [] and not (home.parent / "outside" / "new.txt").exists()


def test_deleting_through_a_link_or_dots_is_refused(home, calls):
    """The path the user approves must be the place that is really deleted."""
    (home / "Documents" / "keep").mkdir()
    _winapi.CreateJunction(str(home / "Documents" / "keep"), str(home / "Desktop" / "junk"))
    for path in ("Desktop/junk", "Desktop/../Documents/keep"):
        with pytest.raises(ValueError, match=r"really leads to 'Documents\\keep'"):
            files.delete_file(path)
    assert calls == []


def test_hidden_files_are_left_alone(home):
    """Files hidden by Windows cannot be used and are not listed."""
    hidden = home / "Documents" / "hidden.txt"
    hidden.write_text("x")
    ctypes.windll.kernel32.SetFileAttributesW(str(hidden), 2)  # 2 means hidden.
    with pytest.raises(PermissionError):
        files.read_document("Documents/hidden.txt")
    assert "hidden" not in files.list_folder("Documents")


@pytest.mark.parametrize(
    "path", ["~", "Documents", "Desktop/code", "Desktop/code/RT", "Desktop/code/RT/a.txt"]
)
def test_important_folders_cannot_be_deleted_or_moved(path, home, calls):
    """The home folder, main folders and RT's own code stay where they are."""
    (home / "Desktop" / "code" / "RT").mkdir(parents=True)
    (home / "Desktop" / "code" / "RT" / "a.txt").write_text("x")
    with pytest.raises(PermissionError):
        files.delete_file(path)
    with pytest.raises(PermissionError):
        files.move_or_rename(path, "Downloads/moved")
    assert calls == []


def test_rt_cannot_change_its_own_code(home):
    """New files inside RT's program folder could run at the next start."""
    (home / "Desktop" / "code" / "RT").mkdir(parents=True)
    for action in (
        files.create_file,
        files.create_folder,
        lambda p: files.copy_file("Documents/notes.txt", p),
    ):
        with pytest.raises(PermissionError, match="own program"):
            action("Desktop/code/RT/new.txt")


@pytest.mark.parametrize(
    "name",
    ["a.exe", "a.BAT", "a.cmd", "a.ps1", "a.vbs", "a.js", "a.lnk", "a.msi", "a.scr", "a.hta", "a.url",
     "a.py", "a.jar", "a.reg", "a.com", "a.docm", "a.iso", "report.pdf.exe", "noending"],
)  # fmt: skip
def test_open_file_refuses_anything_that_could_run(name, home, calls):
    """Programs, scripts, shortcuts and unknown types never open."""
    (home / "Downloads" / name).write_text("x")
    with pytest.raises(PermissionError, match="could run a program"):
        files.open_file(f"Downloads/{name}")
    assert calls == []


def test_open_file_opens_documents_and_folders(home, calls):
    """Folders use a verb that cannot start a program with the same name."""
    files.open_file("Documents/notes.txt")
    files.open_file("Documents")
    assert calls == [
        ("open", str(home / "Documents" / "notes.txt")),
        ("open", str(home / "Documents"), "explore"),
    ]


def test_text_cannot_be_turned_into_a_program(home):
    """Neither creating, renaming nor copying can produce something Windows would run."""
    with pytest.raises(ValueError, match="plain text"):
        files.create_file("Desktop/run.bat", "format c:")
    for action in (files.move_or_rename, files.copy_file):
        with pytest.raises(PermissionError, match="type"):
            action("Documents/notes.txt", "Desktop/run.ps1")
    assert os.listdir(home / "Desktop") == []


def test_nothing_is_ever_overwritten(home):
    """Create, move and copy all stop when the name is taken."""
    target = home / "Desktop" / "notes.txt"
    target.write_text("keep me")
    for action in (
        lambda: files.create_file("Desktop/notes.txt", "new"),
        lambda: files.create_folder("Desktop/notes.txt"),
        lambda: files.move_or_rename("Documents/notes.txt", "Desktop/notes.txt"),
        lambda: files.move_or_rename("Documents/notes.txt", "Desktop"),
        lambda: files.copy_file("Documents/notes.txt", "Desktop"),
    ):
        with pytest.raises(FileExistsError):
            action()
    assert target.read_text() == "keep me" and (home / "Documents" / "notes.txt").read_text() == "hello"


def test_a_file_that_appears_at_the_last_moment_is_kept(home, monkeypatch):
    """Windows itself refuses to overwrite, even when the first check saw nothing."""
    target = home / "Desktop" / "late.txt"
    target.write_text("keep me")
    monkeypatch.setattr(files, "_new_place", lambda source, destination: target)
    for action in (files.move_or_rename, files.copy_file):
        with pytest.raises(FileExistsError):
            action("Documents/notes.txt", "Desktop/late.txt")
    assert target.read_text() == "keep me"


def test_create_move_copy_and_read(home):
    """The everyday path works, including Gujarati and Hindi names."""
    files.create_folder("Desktop/નવું/काम")
    files.create_file("Desktop/નવું/નોંધ.txt", "નમસ્તે\nदुनिया")
    assert files.read_document("Desktop/નવું/નોંધ.txt") == "નમસ્તે\nदुनिया"
    files.copy_file("Desktop/નવું/નોંધ.txt", "Documents")
    files.move_or_rename("Desktop/નવું/નોંધ.txt", "Desktop/નવું/काम/note.md")
    assert (home / "Documents" / "નોંધ.txt").exists()
    assert (home / "Desktop" / "નવું" / "काम" / "note.md").exists()
    assert not (home / "Desktop" / "નવું" / "નોંધ.txt").exists()


def test_a_folder_cannot_move_into_itself(home):
    """This would otherwise fail with a confusing Windows error."""
    files.create_folder("Desktop/a")
    with pytest.raises(ValueError, match="inside"):
        files.move_or_rename("Desktop/a", "Desktop/a/b")


def test_desktop_inside_onedrive_is_found(home):
    """Windows often moves Desktop into OneDrive, but people still say Desktop."""
    (home / "OneDrive" / "Pictures").mkdir(parents=True)
    files.create_folder("Pictures/trip")
    assert (home / "OneDrive" / "Pictures" / "trip").is_dir()
    with pytest.raises(PermissionError, match="main folders"):
        files.delete_file("Pictures")


def test_delete_goes_to_the_recycle_bin(home, calls):
    """The only way RT deletes is through send2trash."""
    files.delete_file("Documents/notes.txt")
    assert calls == [("bin", str(home / "Documents" / "notes.txt"))]
    with pytest.raises(FileNotFoundError):
        files.delete_file("Documents/missing.txt")


@pytest.mark.parametrize(
    ("switched_off", "megabytes", "refused"), [(1, 100, True), (0, 0, True), (0, 100, False)]
)
def test_files_the_bin_cannot_hold_are_not_deleted(home, monkeypatch, switched_off, megabytes, refused):
    """Windows would delete these forever without saying so."""
    monkeypatch.undo()  # Bring back the real check, then fake only the Windows settings it reads.
    values = {"NukeOnDelete": switched_off, "MaxCapacity": megabytes}
    monkeypatch.setattr(files.winreg, "OpenKey", lambda *args: open(os.devnull))
    monkeypatch.setattr(files.winreg, "QueryValueEx", lambda key, name: (values[name], 4))
    if refused:
        with pytest.raises(PermissionError, match="lost forever"):
            files._check_recycle_bin(home / "Documents")
    else:
        files._check_recycle_bin(home / "Documents")


def test_find_files_filters_and_sorts(home):
    """Search uses every word, the kind and the age, and shows the newest first."""
    for age, name in enumerate(["Resume new.pdf", "resume old.pdf", "resume.png"]):
        file = home / "Downloads" / name
        file.write_text("x")
        os.utime(file, (file.stat().st_mtime - age * 10 * 86_400,) * 2)
    assert [line.split(" (")[0] for line in files.find_files("RESUME", "documents").splitlines()] == [
        "Downloads\\Resume new.pdf",
        "Downloads\\resume old.pdf",
    ]
    assert "old" not in files.find_files("resume", changed_within_days=5)
    assert files.find_files("resume old", "images") == "Nothing found."
    assert files.find_files("downloads", "folders") == "Downloads\\ (folder)"
    (home / "Desktop" / "node_modules").mkdir()
    (home / "Desktop" / "node_modules" / "resume.md").touch()
    assert "node_modules" not in files.find_files("resume")


def test_find_and_list_have_limits(home, monkeypatch):
    """Large folders and slow disks cannot flood the AI or freeze RT."""
    for number in range(120):
        (home / "Downloads" / f"{number}.txt").touch()
    assert len(files.find_files(folder="Downloads").splitlines()) == 21
    assert len(files.list_folder("Downloads").splitlines()) == 101
    monkeypatch.setattr(files, "SEARCH_SECONDS", -1)
    assert "ran out of time" in files.find_files()


def test_read_document_limits(home):
    """Large, binary and non-text files are handled without filling the memory."""
    folder = home / "Documents"
    (folder / "big.txt").write_text("a" * (files.READ_LIMIT + 5))
    (folder / "utf16.txt").write_text("નમસ્તે", encoding="utf-16")
    (folder / "binary.txt").write_bytes(b"MZ\0\0")
    assert "Only the first part" in files.read_document("Documents/big.txt")
    assert files.read_document("Documents/utf16.txt") == "નમસ્તે"
    for name in ("binary.txt", "report.pdf"):
        with pytest.raises(ValueError):
            files.read_document(f"Documents/{name}")


def test_organise_previews_then_sorts(home):
    """The preview changes nothing, and applying never overwrites or touches unknown types."""
    folder = home / "Downloads"
    for name in ("a.pdf", "b.jpg", "taken.jpg", "setup.exe", "odd.xyz", "half.crdownload"):
        (folder / name).write_text(name)
    (folder / "Images").mkdir()
    (folder / "Images" / "taken.jpg").write_text("older")

    before = sorted(folder.rglob("*"))
    assert "Images: 2 (b.jpg, taken.jpg)" in files.preview_organise_folder("Downloads")
    assert sorted(folder.rglob("*")) == before

    assert files.organise_folder("Downloads").startswith("Sorted 3 files. 1 stayed")
    assert (folder / "Documents" / "a.pdf").exists() and (folder / "Programs" / "setup.exe").exists()
    assert (folder / "Images" / "taken.jpg").read_text() == "older" and (folder / "taken.jpg").exists()
    assert (folder / "odd.xyz").exists() and (folder / "half.crdownload").exists()


def test_organise_does_not_follow_a_planted_folder(home):
    """A group folder that is really a link elsewhere is not used."""
    (home / "Downloads" / "a.pdf").write_text("x")
    _winapi.CreateJunction(str(home.parent / "outside"), str(home / "Downloads" / "Documents"))
    assert files.organise_folder("Downloads").startswith("Sorted 0 files. 1 stayed")
    assert (home / "Downloads" / "a.pdf").exists()
