"""Validate and read files from operator-authorized skill directories."""

from contextlib import ExitStack
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import stat


MAX_FILE_BYTES = 256 * 1024
MAX_INVENTORY_ENTRIES = 512
MAX_INVENTORY_DEPTH = 4
MAX_INVENTORY_FILES = 128
SKILL_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
WINDOWS_DEVICE = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", re.I)


class SkillError(Exception):
    """Safe error text to send to the client."""


if os.name == "nt":
    import ctypes
    from ctypes import wintypes
    import msvcrt

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    file_attributes = kernel32.GetFileAttributesW
    file_attributes.argtypes = (wintypes.LPCWSTR,)
    file_attributes.restype = wintypes.DWORD
    final_path = kernel32.GetFinalPathNameByHandleW
    final_path.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
    final_path.restype = wintypes.DWORD
    create_file = kernel32.CreateFileW
    create_file.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create_file.restype = wintypes.HANDLE
    close_handle = kernel32.CloseHandle
    close_handle.argtypes = (wintypes.HANDLE,)
    file_information = kernel32.GetFileInformationByHandle

    class FileInformation(ctypes.Structure):
        _fields_ = [
            ("attributes", wintypes.DWORD), ("created", wintypes.FILETIME),
            ("accessed", wintypes.FILETIME), ("written", wintypes.FILETIME),
            ("volume", wintypes.DWORD), ("size_high", wintypes.DWORD),
            ("size_low", wintypes.DWORD), ("links", wintypes.DWORD),
            ("index_high", wintypes.DWORD), ("index_low", wintypes.DWORD),
        ]

    file_information.argtypes = (wintypes.HANDLE, ctypes.POINTER(FileInformation))
    INVALID_HANDLE = wintypes.HANDLE(-1).value
    READ_ATTRIBUTES, SHARE_ALL, OPEN_EXISTING = 0x80, 0x7, 3
    # Directories need backup semantics; the reparse flag opens a link itself, never its target.
    OPEN_OBJECT_ITSELF = 0x02000000 | 0x00200000

    def extended_path(path: Path) -> str:
        """The form GetFinalPathNameByHandleW reports for an exact, link-free `path`."""
        text = str(path)
        return "\\\\?\\UNC\\" + text[2:] if text.startswith("\\\\") else "\\\\?\\" + text

    def handle_path(handle) -> str:
        size = final_path(handle, None, 0, 0)
        if not size:
            raise ctypes.WinError(ctypes.get_last_error())
        buffer = ctypes.create_unicode_buffer(size)
        size = final_path(handle, buffer, len(buffer), 0)
        if not 0 < size < len(buffer):
            raise SkillError("Could not verify opened path")
        return buffer.value


def is_link(path: Path) -> bool:
    if os.name == "nt":
        attributes = file_attributes(str(path))
        if attributes == 0xFFFFFFFF:
            raise ctypes.WinError(ctypes.get_last_error())
        return bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return stat.S_ISLNK(path.lstat().st_mode)


def resolve_plain_path(
    path: Path, parent: Path | None = None, *, inspected: Path | None = None,
) -> Path:
    """Inspect each component without following links, then check containment.

    `inspected` is an ancestor whose own components the caller already inspected in this
    request; only components below it are checked again. A link swapped in above it later
    is caught by containment here and by the opened-path checks in read_open_file.
    """
    current = inspected or Path(path.anchor)
    for part in path.relative_to(current).parts:
        current /= part
        if is_link(current):
            raise SkillError("Unauthorized path")

    resolved = path.resolve(strict=True)
    if parent is not None and not resolved.is_relative_to(parent):
        raise SkillError("Unauthorized path")
    return resolved


def configured_roots(value: str | None) -> tuple[Path, ...]:
    if not value:
        raise SkillError("Set SKILLBRIDGE_ROOTS to one or more absolute skill roots.")

    roots = []
    for entry in value.split(os.pathsep):
        root = Path(entry)
        if not root.is_absolute() or ".." in root.parts:
            raise SkillError("Each SKILLBRIDGE_ROOTS entry must be an absolute directory.")
        try:
            root = resolve_plain_path(root)
            if not root.is_dir():
                raise SkillError("Not a directory")
        except (OSError, ValueError, SkillError) as error:
            raise SkillError("Each SKILLBRIDGE_ROOTS entry must be an accessible, non-link directory.") from error
        roots.append(root)
    return tuple(roots)


def reference_parts(path: str) -> tuple[str, ...]:
    parts = tuple(re.split(r"[/\\]", path))
    for part in parts:
        if (
            not part
            or part.startswith(".")
            or part.endswith((".", " "))
            or any(char in '<>:"|?*' or ord(char) < 32 for char in part)
            or WINDOWS_DEVICE.fullmatch(part.partition(".")[0].rstrip(" "))
        ):
            raise SkillError("Invalid reference path")
    return parts


def find_skill(
    roots: tuple[Path, ...],
    name: str,
    *,
    names_by_root: dict[Path, set[str]] | None = None,
    roots_inspected: bool = False,
) -> Path:
    """Return the first root's directory for `name`; every caller gets the same decision.

    Existence, links, type and exact case are always decided by inspecting `root / name`
    itself, so a name enumerated from anywhere else can never authorize anything.
    `roots_inspected` says the caller already inspected each root's own ancestors in this
    request; `names_by_root` only supplies the exact-case listing on POSIX.
    """
    if not SKILL_NAME.fullmatch(name):
        raise SkillError("Invalid skill name")
    if os.name == "nt" and WINDOWS_DEVICE.fullmatch(name):
        raise SkillError("Skill not found")

    for root in roots:
        try:
            skill = resolve_plain_path(root / name, root, inspected=root if roots_inspected else None)
            # POSIX resolution can retain the input spelling on case-insensitive volumes.
            if os.name == "nt":
                exact = skill.name == name
            else:
                names = os.listdir(root) if names_by_root is None else names_by_root[root]
                exact = name in names
            if exact and skill.is_dir():
                return skill
        except (FileNotFoundError, NotADirectoryError):
            continue
        except (OSError, ValueError) as error:
            raise SkillError("Could not access skill") from error
    raise SkillError("Skill not found")


DIRECTORY_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)


def open_directory(path: Path, stack: ExitStack) -> int:
    """POSIX: open `path` by directory descriptor, so a link anywhere in it is never followed."""
    directory = os.open(path.anchor, DIRECTORY_FLAGS)
    stack.callback(os.close, directory)
    for part in path.parts[1:]:
        directory = os.open(part, DIRECTORY_FLAGS, dir_fd=directory)
        stack.callback(os.close, directory)
    return directory


def read_open_file(path: Path) -> str:
    with ExitStack() as stack:
        if os.name == "nt":
            fd = os.open(path, os.O_RDONLY | os.O_BINARY)
            stack.callback(os.close, fd)
            if handle_path(msvcrt.get_osfhandle(fd)) != extended_path(path):
                raise SkillError("Unauthorized path")
        else:
            directory = open_directory(path.parent, stack)
            fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            stack.callback(os.close, fd)

        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise SkillError("Unauthorized path")
        if info.st_nlink != 1:
            raise SkillError("Unauthorized path")
        if info.st_size > MAX_FILE_BYTES:
            raise SkillError("File too large")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            # Bound the read in case the file grows after fstat.
            data = stream.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise SkillError("File too large")
        return data.decode("utf-8")


def skill_file(skill: Path, parts: tuple[str, ...], missing: str) -> Path:
    """Locate a file in a skill that find_skill returned during this request."""
    try:
        # find_skill inspected the root and its ancestors; recheck the skill and below.
        file = resolve_plain_path(skill.joinpath(*parts), skill, inspected=skill.parent)
        if file.is_file():
            return file
    except (FileNotFoundError, NotADirectoryError):
        pass
    except (OSError, ValueError) as error:
        raise SkillError("Could not access skill file") from error
    raise SkillError(missing)


def read_text(file: Path, missing: str) -> str:
    try:
        return read_open_file(file)
    except (FileNotFoundError, NotADirectoryError) as error:
        raise SkillError(missing) from error
    except (OSError, UnicodeError) as error:
        raise SkillError("Could not read skill file as UTF-8") from error


@dataclass
class SkillFiles:
    """Verified supporting files, and which budgets or failures left the inventory partial."""

    files: list[tuple[str, int]] = field(default_factory=list)
    limits: set[str] = field(default_factory=set)


def inventory_name(name: str) -> bool:
    """Whether read_reference could address `name` as exactly one path component."""
    try:
        name.encode("utf-8")
        return len(reference_parts(name)) == 1
    except (UnicodeError, SkillError):
        return False


if os.name == "nt":
    def verified_entry(path: Path) -> tuple[bool, int] | None:
        """Open `path` itself, never a link target; return (is_directory, size) when the opened
        object is a plain directory, or a regular file with one link, at exactly `path`."""
        handle = create_file(str(path), READ_ATTRIBUTES, SHARE_ALL, None, OPEN_EXISTING,
                             OPEN_OBJECT_ITSELF, None)
        if handle == INVALID_HANDLE:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            info = FileInformation()
            if not file_information(handle, ctypes.byref(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            if info.attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                return None
            try:
                if handle_path(handle) != extended_path(path):
                    return None
            except SkillError:  # The path changed while it was being read: unverified.
                return None
            if info.attributes & stat.FILE_ATTRIBUTE_DIRECTORY:
                return True, 0
            if info.links != 1:
                return None
            return False, info.size_high << 32 | info.size_low
        finally:
            close_handle(handle)

    class VerifiedDirectory:
        """Lists by path; every entry is then verified on its own, so a directory swapped
        after verification can only make entries disappear, never contribute them."""

        def __init__(self, path: Path):
            if verified_entry(path) != (True, 0):
                raise SkillError("Unauthorized path")
            self.path = path

        def entries(self):
            return os.scandir(self.path)

        def entry(self, name: str) -> tuple[bool, int] | None:
            return verified_entry(self.path / name)

        def child(self, name: str) -> "VerifiedDirectory":
            return VerifiedDirectory(self.path / name)

        def close(self):
            pass
else:
    class VerifiedDirectory:
        """Holds a descriptor for the directory itself; entries are examined relative to it."""

        def __init__(self, path: Path | None = None, *, parent: int | None = None, name: str = ""):
            with ExitStack() as stack:
                if parent is None:
                    directory = open_directory(path, stack)
                    self.fd = os.dup(directory)
                else:
                    self.fd = os.open(name, DIRECTORY_FLAGS, dir_fd=parent)

        def entries(self):
            return os.scandir(self.fd)

        def entry(self, name: str) -> tuple[bool, int] | None:
            info = os.stat(name, dir_fd=self.fd, follow_symlinks=False)
            if stat.S_ISDIR(info.st_mode):
                return True, 0
            if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                return False, info.st_size
            return None

        def child(self, name: str) -> "VerifiedDirectory":
            return VerifiedDirectory(parent=self.fd, name=name)

        def close(self):
            os.close(self.fd)


def list_skill_files(skill: Path) -> SkillFiles:
    """Inventory supporting files of a skill that find_skill returned during this request.

    Walks depth first in name order without following links and never reads file contents.
    A name or size is reported only after the object itself is verified as a regular,
    single-link file in its verified directory; hidden, invalid, linked and other entries
    are omitted. Stops at the entry, depth and file budgets and records which one hit.
    """
    result = SkillFiles()
    examined = 0
    try:
        top = VerifiedDirectory(skill)
    except (OSError, ValueError) as error:
        raise SkillError("Could not access skill") from error

    def walk(directory: VerifiedDirectory, parts: tuple[str, ...]) -> bool:
        """Return False once a budget stops the whole inventory."""
        nonlocal examined
        names = []
        try:
            with directory.entries() as entries:
                for entry in entries:
                    if examined == MAX_INVENTORY_ENTRIES:
                        result.limits.add("entries")
                        break
                    examined += 1
                    # load_skill already serves the root SKILL.md.
                    if inventory_name(entry.name) and (parts or not is_manifest(entry.name)):
                        names.append(entry.name)
        except OSError:
            result.limits.add("unreadable")
            return True
        for name in sorted(names):
            try:
                kind = directory.entry(name)
            except FileNotFoundError:
                continue
            except OSError:
                result.limits.add("unreadable")
                continue
            if kind is None:
                continue
            is_directory, size = kind
            path = (*parts, name)
            if not is_directory:
                if len(result.files) == MAX_INVENTORY_FILES:
                    result.limits.add("files")
                    return False
                result.files.append(("/".join(path), size))
            elif len(path) == MAX_INVENTORY_DEPTH:
                result.limits.add("depth")
            else:
                try:
                    child = directory.child(name)
                except (OSError, SkillError):
                    result.limits.add("unreadable")
                    continue
                try:
                    if not walk(child, path):
                        return False
                finally:
                    child.close()
        return "entries" not in result.limits

    try:
        walk(top, ())
    finally:
        top.close()
    return result


def is_manifest(name: str) -> bool:
    # Windows volumes resolve SKILL.md case-insensitively, so load_skill serves any casing.
    return name.casefold() == "skill.md" if os.name == "nt" else name == "SKILL.md"
