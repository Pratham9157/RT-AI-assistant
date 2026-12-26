"""File and folder actions: find, list, open, read, create, move, copy, delete and organise.

Why this exists: a wrong or tricked AI must not be able to damage the PC through files. So
every path goes through safe_path(), which allows only visible places inside the user's home
folder, and no action here can overwrite a file. Deletes go to the Recycle Bin.
"""

import ctypes
import heapq
import os
import re
import stat
import time
import unicodedata
import winreg
from collections import Counter, deque
from datetime import datetime
from pathlib import Path, PureWindowsPath
from typing import Annotated, Literal

from pydantic import Field
from send2trash import send2trash

from rt.tools.registry import Risk, tool

# Plain text that RT can read and create. Script types are left out on purpose.
TEXT_TYPES = {
    ".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".yaml", ".yml", ".log", ".srt", ".html", ".htm",
}  # fmt: skip

# File types by group. organise_folder uses the names as folder names, find_files as filters.
GROUPS = {
    "Documents": TEXT_TYPES | {
        ".pdf", ".doc", ".docx", ".odt", ".rtf", ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".odp", ".epub",
    },
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic", ".tif", ".tiff", ".svg", ".ico"},
    "Videos": {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".m4v", ".3gp"},
    "Music": {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac", ".wma", ".opus"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Programs": {".exe", ".msi", ".msix", ".msixbundle", ".appx"},
}  # fmt: skip

# The only types open_file accepts. Listing what is allowed is safer than listing what is not,
# because Windows can run dozens of file types and new ones keep appearing.
OPENABLE = set().union(*(types for group, types in GROUPS.items() if group != "Programs"))

# The user's main folders. RT works inside them but never moves or deletes the folders themselves.
MAIN_FOLDERS = {
    "desktop", "documents", "downloads", "pictures", "music", "videos", "onedrive", "contacts",
    "favorites", "links", "saved games", "searches",
}  # fmt: skip

# RT's own program folder. Changing it could switch off the safety gate at the next start.
RT_FOLDER = Path(__file__).resolve().parents[2]

# Names Windows treats as devices instead of files, whatever ending they have (CON.txt too).
DEVICE_NAME = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(COM|LPT)[0-9¹²³]", re.IGNORECASE)
# Invisible characters that reverse text, used to make "exe.txt" look like "txt.exe" or the opposite.
# The joiners that Hindi and Gujarati need are not in this list.
REVERSING = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")

# Windows' own file functions. use_last_error keeps the error code so it can be reported.
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

READ_LIMIT = 20_000  # Characters taken from one document. The AI gets less: see rt/brain/loop.py.
READ_BYTES = 1_000_000  # Bytes read from the disk, so a huge file cannot fill the memory.
# Folders find_files does not enter. AppData is private, and the others hold thousands of code files
# that programs made or downloaded.
NOT_SEARCHED = {"appdata", "node_modules", "site-packages", "__pycache__"}
SEARCH_SECONDS = 8.0  # How long find_files may look before it returns what it has.

# Shared description, so the AI learns the path rules once for every action.
PathText = Annotated[
    str,
    Field(min_length=1, max_length=400, description="From the home folder, e.g. 'Downloads/a.txt'"),
]
# For a second path in the same action. The first one has already explained it.
SecondPath = Annotated[str, Field(min_length=1, max_length=400)]


# ---------- Path checks ----------


def _onedrive(home: Path) -> Path:
    """Return the OneDrive folder. Windows often moves Desktop and Documents into it."""
    return Path(os.environ.get("OneDrive") or home / "OneDrive")


def safe_path(text: str, *, exact: bool = False) -> Path:
    """Turn a path from the AI into a real one, or raise if RT may not use it.

    With exact=True the path must also lead straight to its target, without ".." or links. Risky
    actions use this, so the path the user approves is the place that is really changed.
    """
    # 1. Refuse odd text before Windows can give it a special meaning.
    text = text.strip()
    if not text or re.search(r'[<>"|?*\x00-\x1f]', text) or REVERSING.search(text):
        raise ValueError("That is not a valid path. Wildcards and special characters are not allowed.")
    given = PureWindowsPath(text)
    # Only "C:\" style drives. This refuses network paths, "\\?\" device paths and "C:name".
    if given.drive and not (re.fullmatch("[A-Za-z]:", given.drive) and given.root):
        raise ValueError("Network, device and drive-relative paths are not allowed.")
    for part in given.parts[1:] if given.anchor else given.parts:
        # "file.txt:hidden" is a hidden extra stream inside the file.
        if ":" in part:
            raise ValueError("':' is not allowed in a file name.")
        if part == "..":
            continue  # Followed and checked in step 3.
        # Windows drops trailing dots and spaces, so "a.exe." would really be "a.exe".
        if part != part.rstrip(". "):
            raise ValueError("A name cannot end with a dot or a space.")
        if DEVICE_NAME.fullmatch(part.split(".")[0].rstrip()):
            raise ValueError(f"{part!r} is a name reserved by Windows.")

    # 2. Paths without a drive start at the home folder, or in OneDrive if the folder moved there.
    home = Path.home().resolve()
    if given.parts[:1] == ("~",):
        given = PureWindowsPath(*given.parts[1:])
    base = home
    if given.parts and not given.anchor and not (home / given.parts[0]).exists():
        if (_onedrive(home) / given.parts[0]).exists():
            base = _onedrive(home).resolve()
    full = base / given

    # 3. Follow "..", links, junctions and short names, then check where the path really ends.
    real = full.resolve()
    if not real.is_relative_to(home):
        raise PermissionError("RT only works with files inside your home folder.")
    step = home
    for part in real.relative_to(home).parts:
        # Checked before moving into the part, so "step" is still its parent folder here.
        # Files in Documents\PowerShell run by themselves whenever PowerShell starts.
        startup = step.name.lower() == "documents" and part.lower() in {"powershell", "windowspowershell"}
        step /= part
        # Dot folders such as .ssh hold passwords and keys. AppData holds every app's private data.
        if startup or part.startswith(".") or part.lower() == "appdata" or _is_hidden(step):
            raise PermissionError("RT does not use hidden or system files and folders.")

    if exact and real != full:
        raise ValueError(f"That path really leads to '{_show(real)}'. Use that path instead.")
    return real


def _is_hidden(path: Path) -> bool:
    """Say whether Windows marks this file or folder as hidden. A missing one is not hidden."""
    try:
        return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_HIDDEN)
    except FileNotFoundError:
        return False


def _is_link(info: os.stat_result) -> bool:
    """Say whether this is a link or a junction, which is a folder that leads somewhere else."""
    return info.st_reparse_tag in (stat.IO_REPARSE_TAG_SYMLINK, stat.IO_REPARSE_TAG_MOUNT_POINT)


def _show(path: Path) -> str:
    """Write a path from the home folder, which is short and works as input to other actions."""
    home = Path.home().resolve()
    return str(path.relative_to(home)) if path.is_relative_to(home) else str(path)


def _changeable(text: str, *, exact: bool = False) -> Path:
    """Check a path where RT will create, move or sort something."""
    path = safe_path(text, exact=exact)
    if path == Path.home().resolve():
        raise PermissionError("Choose a folder inside your home folder, not the home folder itself.")
    if path.is_relative_to(RT_FOLDER):
        raise PermissionError("RT does not change its own program files.")
    return path


def _removable(text: str) -> Path:
    """Check something that will be deleted or moved away. It must exist and not be essential."""
    path = _changeable(text, exact=True)
    home = Path.home().resolve()
    if path.name.lower() in MAIN_FOLDERS and path.parent in (home, _onedrive(home).resolve()):
        raise PermissionError("RT does not move or delete your main folders.")
    # Moving a parent folder would move RT's own program along with it.
    if RT_FOLDER.is_relative_to(path):
        raise PermissionError("That folder contains RT's own program files.")
    if not path.exists():
        raise FileNotFoundError(f"There is nothing at '{_show(path)}'.")
    return path


def _new_place(source: Path, destination: str) -> Path:
    """Work out where a move or copy ends up, and refuse to replace anything."""
    target = _changeable(destination)
    # "Move it to Documents" names a folder, so keep the file's own name inside it.
    if target.is_dir():
        target = _changeable(str(target / source.name))
    if target.is_relative_to(source):
        raise ValueError("The new place is the same as, or inside, the old one.")
    if target.exists():
        raise FileExistsError(f"'{_show(target)}' already exists. RT never overwrites files.")
    if not target.parent.is_dir():
        raise FileNotFoundError(f"The folder '{_show(target.parent)}' does not exist. Create it first.")
    # Stops harmless text from being turned into something Windows would run.
    changed = target.suffix.lower() != source.suffix.lower()
    if source.is_file() and changed and target.suffix.lower() not in OPENABLE:
        raise PermissionError(f"RT does not change a file's type to '{target.suffix}'.")
    return target


# ---------- Looking ----------


def _plain(text: str) -> str:
    """Ignore capitals and different ways of typing the same Hindi or Gujarati letter."""
    return unicodedata.normalize("NFC", text).casefold()


def _visible(folder: Path) -> list[os.DirEntry]:
    """List a folder without hidden items and links. A folder that cannot be read gives nothing."""
    try:
        with os.scandir(folder) as entries:
            shown = []
            for entry in entries:
                info = entry.stat(follow_symlinks=False)
                hidden = info.st_file_attributes & stat.FILE_ATTRIBUTE_HIDDEN
                if not hidden and not entry.name.startswith(".") and not _is_link(info):
                    shown.append(entry)
            return shown
    except OSError:
        return []


def _describe(entry: os.DirEntry) -> str:
    """Write one line about a file or folder: where it is, its size and when it changed."""
    path = _show(Path(entry.path))
    if entry.is_dir():
        return f"{path}\\ (folder)"
    info = entry.stat()
    changed = datetime.fromtimestamp(info.st_mtime).strftime("%Y-%m-%d %H:%M")
    return f"{path} ({max(1, info.st_size // 1024)} KB, changed {changed})"


@tool(Risk.SAFE, untrusted_output=True)
def find_files(
    name: Annotated[str, Field(max_length=100, description="Words in the file name. Empty matches all")] = "",
    kind: Literal["any", "documents", "images", "videos", "music", "archives", "programs", "folders"] = "any",
    changed_within_days: Annotated[int, Field(ge=0, le=3650, description="0 means any time")] = 0,
    folder: Annotated[str, Field(max_length=400, description="Where to look, e.g. 'Downloads'")] = "~",
) -> str:
    """Find files or folders by name, kind and age, also in subfolders. Newest first, 20 at most."""
    start = safe_path(folder)
    if not start.is_dir():
        raise NotADirectoryError(f"'{_show(start)}' is not a folder.")
    words = _plain(name).split()
    types = GROUPS.get(kind.capitalize())  # None for "any" and "folders".
    oldest = time.time() - changed_within_days * 86_400 if changed_within_days else 0
    deadline = time.monotonic() + SEARCH_SECONDS

    # Go through folders level by level, so the likely places come before deep ones.
    found: list[tuple[float, str, os.DirEntry]] = []
    waiting, out_of_time = deque([start]), False
    while waiting and not out_of_time:
        for entry in _visible(waiting.popleft()):
            if time.monotonic() > deadline:
                out_of_time = True
                break
            is_folder = entry.is_dir()
            if is_folder and entry.name.lower() not in NOT_SEARCHED:
                waiting.append(Path(entry.path))
            if kind == "folders" and not is_folder or types and (is_folder or _type(entry.name) not in types):
                continue
            changed = entry.stat().st_mtime
            if changed >= oldest and all(word in _plain(entry.name) for word in words):
                found.append((changed, entry.path, entry))

    lines = [_describe(entry) for _, _, entry in heapq.nlargest(20, found)]
    if len(found) > len(lines):
        lines.append(f"...and {len(found) - len(lines)} more. Use more exact words to narrow it down.")
    if out_of_time:
        lines.append("The search ran out of time, so there may be more. Try a smaller folder.")
    return "\n".join(lines) or "Nothing found."


def _type(name: str) -> str:
    """Return a file name's ending in small letters, such as ".pdf"."""
    return os.path.splitext(name)[1].lower()


@tool(Risk.SAFE, untrusted_output=True)
def list_folder(folder: Annotated[str, Field(max_length=400, description="e.g. 'Desktop'")] = "~") -> str:
    """List what is directly inside a folder, 100 items at most."""
    path = safe_path(folder)
    if not path.is_dir():
        raise NotADirectoryError(f"'{_show(path)}' is not a folder.")
    entries = sorted(_visible(path), key=lambda e: (not e.is_dir(), e.name.lower()))
    lines = [_describe(entry) for entry in entries[:100]]
    if len(entries) > 100:
        lines.append(f"...and {len(entries) - 100} more.")
    return "\n".join(lines) or "The folder is empty."


@tool(Risk.SAFE, untrusted_output=True)
def read_document(path: PathText) -> str:
    """Read a text file, such as .txt, .md, .csv or .html. Not PDF or Word yet."""
    file = safe_path(path)
    if file.suffix.lower() not in TEXT_TYPES:
        raise ValueError(f"RT can only read plain text files for now, not '{file.suffix}'.")
    with file.open("rb") as stream:
        data = stream.read(READ_BYTES)
    # Notepad can save as UTF-16, which starts with one of these two marks.
    encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    text = data.decode(encoding, errors="replace")
    if "\0" in text:
        raise ValueError("That file does not contain readable text.")
    if len(text) > READ_LIMIT or file.stat().st_size > READ_BYTES:
        text = text[:READ_LIMIT] + "\n[The file is longer. Only the first part is shown.]"
    return text or "The file is empty."


# ---------- Small changes ----------


@tool(Risk.CHANGES)
def open_file(path: PathText) -> str:
    """Open a document, picture, video, song, archive or folder in its usual app. Not programs or scripts."""
    target = safe_path(path)
    if not target.exists():
        raise FileNotFoundError(f"There is nothing at '{_show(target)}'. Use find_files to look for it.")
    if target.is_dir():
        # "explore" works only on folders. Plain "open" on "report" could start "report.exe" instead.
        os.startfile(target, "explore")
    elif target.suffix.lower() in OPENABLE:
        os.startfile(target)
    else:
        raise PermissionError(f"RT does not open '{target.suffix}' files, because they could run a program.")
    return "Opened."


@tool(Risk.CHANGES)
def create_file(path: PathText, content: Annotated[str, Field(max_length=100_000)] = "") -> str:
    """Create a new text file, such as .txt, .md, .csv or .html. Never replaces a file."""
    file = _changeable(path)
    if file.suffix.lower() not in TEXT_TYPES:
        raise ValueError(f"RT can only create plain text files such as .txt or .md, not '{file.suffix}'.")
    if not file.parent.is_dir():
        raise FileNotFoundError(f"The folder '{_show(file.parent)}' does not exist. Create it first.")
    # Mode "x" makes Windows itself refuse if the file exists, even if it appeared a moment ago.
    with file.open("x", encoding="utf-8", newline="") as stream:
        stream.write(content)
    return f"Created '{_show(file)}'."


@tool(Risk.CHANGES)
def create_folder(path: PathText) -> str:
    """Create a new folder, and any missing folders above it."""
    folder = _changeable(path)
    folder.mkdir(parents=True)  # Raises an error if it already exists.
    return f"Created '{_show(folder)}'."


@tool(Risk.CHANGES)
def move_or_rename(source: PathText, destination: SecondPath) -> str:
    """Move or rename a file or folder. The destination is a new path or a folder. Never overwrites."""
    old = _removable(source)
    new = _new_place(old, destination)
    os.rename(old, new)  # On Windows this fails instead of replacing an existing file.
    return f"Moved to '{_show(new)}'."


@tool(Risk.CHANGES)
def copy_file(source: PathText, destination: SecondPath) -> str:
    """Copy one file. The destination is a new path or a folder. Never overwrites."""
    old = safe_path(source)
    if not old.is_file():
        raise FileNotFoundError(f"There is no file at '{_show(old)}'.")
    new = _new_place(old, destination)
    # The Windows copy keeps the "came from the internet" mark that triggers security warnings.
    # The last argument makes it fail if the new file exists.
    if not _kernel32.CopyFileW(str(old), str(new), True):
        raise ctypes.WinError(ctypes.get_last_error())
    return f"Copied to '{_show(new)}'."


# ---------- Risky changes ----------


@tool(Risk.RISKY)
def delete_file(path: PathText) -> str:
    """Move one file or folder to the Recycle Bin."""
    target = _removable(path)
    _check_recycle_bin(target)
    send2trash(str(target))
    return f"Moved '{_show(target)}' to the Recycle Bin."


def _check_recycle_bin(target: Path) -> None:
    """Refuse if Windows would delete this forever because the bin is switched off or too small."""
    # Each drive has its own bin settings, stored under the drive's unique id.
    volume = ctypes.create_unicode_buffer(60)
    _kernel32.GetVolumeNameForVolumeMountPointW(target.anchor, volume, len(volume))
    drive_id = re.search(r"\{.+\}", volume.value)
    if not drive_id:
        raise OSError("RT could not check the Recycle Bin, so nothing was deleted.")
    key_name = r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume" + "\\" + drive_id[0]
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_name) as key:
            switched_off = winreg.QueryValueEx(key, "NukeOnDelete")[0]
            capacity = winreg.QueryValueEx(key, "MaxCapacity")[0] * 1024 * 1024  # Stored in megabytes.
    except FileNotFoundError:
        return  # The user never changed or used this bin, so Windows' normal settings apply.
    inside = (Path(top, name) for top, _, names in os.walk(target) for name in names)
    size = target.stat().st_size if target.is_file() else sum(file.lstat().st_size for file in inside)
    if switched_off or size > capacity:
        raise PermissionError("Not deleted: the Recycle Bin cannot hold this, so it would be lost forever.")


def _sorting_plan(folder: str) -> tuple[Path, list[tuple[Path, str]]]:
    """Decide which loose files go into which group folder, without moving anything."""
    path = _changeable(folder, exact=True)
    if not path.is_dir():
        raise NotADirectoryError(f"'{_show(path)}' is not a folder.")
    group_of = {ending: group for group, endings in GROUPS.items() for ending in endings}
    # Files of an unknown type stay where they are.
    plan = [
        (Path(entry.path), group_of[_type(entry.name)])
        for entry in _visible(path)
        if entry.is_file() and _type(entry.name) in group_of
    ]
    return path, plan


@tool(Risk.SAFE, untrusted_output=True)
def preview_organise_folder(folder: PathText) -> str:
    """Show what organise_folder would do, without changing anything. Use this first."""
    _, plan = _sorting_plan(folder)
    lines = []
    for group, count in Counter(group for _, group in plan).items():
        examples = ", ".join([file.name for file, g in plan if g == group][:5])
        lines.append(f"{group}: {count} ({examples}{', ...' if count > 5 else ''})")
    return "\n".join(lines) or "There is nothing to sort."


@tool(Risk.RISKY)
def organise_folder(folder: PathText) -> str:
    """Sort a folder's loose files into Documents, Images, Videos, Music, Archives and Programs subfolders."""
    path, plan = _sorting_plan(folder)
    moved = skipped = 0
    for file, group in plan:
        try:
            # exact=True refuses a group folder that is really a link to somewhere else.
            place = _changeable(str(path / group), exact=True)
            place.mkdir(exist_ok=True)
            os.rename(file, place / file.name)
            moved += 1
        except (OSError, ValueError):
            skipped += 1  # The name is taken, or an app is using the file. Leave it in place.
    left = f" {skipped} stayed because the name was taken or the file was in use." if skipped else ""
    return f"Sorted {moved} files.{left}"
