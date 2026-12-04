"""Validate and read files from operator-authorized skill directories."""

from contextlib import ExitStack
import os
from pathlib import Path
import re
import stat


MAX_FILE_BYTES = 256 * 1024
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


def is_link(path: Path) -> bool:
    if os.name == "nt":
        attributes = file_attributes(str(path))
        if attributes == 0xFFFFFFFF:
            raise ctypes.WinError(ctypes.get_last_error())
        return bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return stat.S_ISLNK(path.lstat().st_mode)


def is_link_entry(entry: os.DirEntry) -> bool:
    """Like is_link, from the attributes the directory listing already returned."""
    if os.name == "nt":
        attributes = entry.stat(follow_symlinks=False).st_file_attributes
        return bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return entry.is_symlink()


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
    entries_by_root: dict[Path, dict[str, os.DirEntry]] | None = None,
) -> Path:
    """Return the first root's directory for `name`.

    With `entries_by_root`, the caller inspected each root's ancestors for this request and
    listed the roots; the listing then answers existence, exact case, links and type.
    """
    if not SKILL_NAME.fullmatch(name):
        raise SkillError("Invalid skill name")
    if os.name == "nt" and WINDOWS_DEVICE.fullmatch(name):
        raise SkillError("Skill not found")

    for root in roots:
        try:
            if entries_by_root is not None:
                entry = entries_by_root[root].get(name)
                if entry is None:
                    continue
                if is_link_entry(entry):
                    raise SkillError("Unauthorized path")
                if entry.is_dir(follow_symlinks=False):
                    return root / name
                continue

            skill = resolve_plain_path(root / name, root)
            # POSIX resolution can retain the input spelling on case-insensitive volumes.
            exact = skill.name == name if os.name == "nt" else name in os.listdir(root)
            if exact and skill.is_dir():
                return skill
        except (FileNotFoundError, NotADirectoryError):
            continue
        except (OSError, ValueError) as error:
            raise SkillError("Could not access skill") from error
    raise SkillError("Skill not found")


def read_open_file(path: Path) -> str:
    with ExitStack() as stack:
        if os.name == "nt":
            fd = os.open(path, os.O_RDONLY | os.O_BINARY)
            stack.callback(os.close, fd)
            handle = msvcrt.get_osfhandle(fd)
            size = final_path(handle, None, 0, 0)
            if not size:
                raise ctypes.WinError(ctypes.get_last_error())
            buffer = ctypes.create_unicode_buffer(size)
            size = final_path(handle, buffer, len(buffer), 0)
            if not 0 < size < len(buffer):
                raise SkillError("Could not verify opened path")
            expected = str(path)
            if expected.startswith("\\\\"):
                expected = "\\\\?\\UNC\\" + expected[2:]
            else:
                expected = "\\\\?\\" + expected
            if buffer.value != expected:
                raise SkillError("Unauthorized path")
        else:
            # Walk by directory descriptor so a link swapped in after validation is never followed.
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            directory = os.open(path.anchor, flags)
            stack.callback(os.close, directory)
            for part in path.parts[1:-1]:
                directory = os.open(part, flags, dir_fd=directory)
                stack.callback(os.close, directory)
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
