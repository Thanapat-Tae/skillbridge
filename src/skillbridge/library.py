"""Validate and read files from operator-authorized skill directories."""

from contextlib import ExitStack
from dataclasses import dataclass, field
import os
from pathlib import Path
import re
import stat
import struct


MAX_FILE_BYTES = 256 * 1024
MAX_INVENTORY_ENTRIES = 512
MAX_INVENTORY_DEPTH = 4
MAX_INVENTORY_FILES = 128
SKILL_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
WINDOWS_DEVICE = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", re.I)


class SkillError(Exception):
    """Safe error text to send to the client."""


class InvalidEncoding(SkillError):
    """File bytes were read but could not be decoded."""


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
    directory_information = kernel32.GetFileInformationByHandleEx
    directory_information.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    directory_information.restype = wintypes.BOOL
    INVALID_HANDLE = wintypes.HANDLE(-1).value
    READ_ATTRIBUTES, SHARE_ALL, OPEN_EXISTING = 0x80, 0x7, 3
    LIST_DIRECTORY, SYNCHRONIZE = 0x1, 0x100000
    # FILE_INFO_BY_HANDLE_CLASS values and ERROR_NO_MORE_FILES.
    ID_BOTH_DIRECTORY, ID_BOTH_DIRECTORY_RESTART, NO_MORE_FILES = 10, 11, 18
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


class _MissingComponent(FileNotFoundError):
    """An exact miss during the component walk, before final resolution."""

    def __init__(self, component: Path):
        super().__init__("Missing path component")
        self.component = component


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
        try:
            if is_link(current):
                raise SkillError("Unauthorized path")
        except FileNotFoundError as error:
            raise _MissingComponent(current) from error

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
            if exact and stat.S_ISDIR(skill.stat().st_mode):
                return skill
        except (FileNotFoundError, NotADirectoryError) as error:
            # A lookup can miss on the final resolve as well as the component
            # walk. Only continue when the root itself is still available.
            try:
                if stat.S_ISDIR(root.lstat().st_mode):
                    continue
            except OSError:
                pass
            raise SkillError("Could not access skill") from error
        except (OSError, ValueError) as error:
            raise SkillError("Could not access skill") from error
    raise SkillError("Skill not found")


DIRECTORY_FLAGS = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)


def open_directory(path: Path, stack: ExitStack, *, flags: int = DIRECTORY_FLAGS) -> int:
    """POSIX: open `path` by directory descriptor, so a link anywhere in it is never followed."""
    directory = os.open(path.anchor, flags)
    stack.callback(os.close, directory)
    for part in path.parts[1:]:
        directory = os.open(part, flags, dir_fd=directory)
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
        info = file.stat()
        if stat.S_ISREG(info.st_mode):
            # A reference's prerequisite manifest is checked but never read.
            if info.st_nlink != 1:
                raise SkillError("Unauthorized path")
            return file
    except (FileNotFoundError, NotADirectoryError):
        pass
    except (OSError, ValueError) as error:
        raise SkillError("Could not access skill file") from error
    raise SkillError(missing)


def _confirm_policy_absence(child: Path) -> None:
    """A transient miss is insufficient. Confirm the entry is still absent."""
    parent = child.parent
    if os.name == "nt":
        # Keep the verified parent open without delete sharing during the
        # second lookup. ERROR_PATH_NOT_FOUND is not a missing leaf.
        # Attribute-only access does not participate in delete sharing.
        handle, info = open_verified(parent, READ_ATTRIBUTES | LIST_DIRECTORY, pin=True)
        try:
            if not info.attributes & stat.FILE_ATTRIBUTE_DIRECTORY:
                raise SkillError("Invalid policy directory")
            attributes = file_attributes(extended_path(child))
            if attributes == 0xFFFFFFFF and ctypes.get_last_error() == 2:
                return  # ERROR_FILE_NOT_FOUND
        finally:
            close_handle(handle)
    else:
        # O_PATH/O_SEARCH allow search-only parents without listing them.
        flags = getattr(os, "O_PATH", getattr(os, "O_SEARCH", os.O_RDONLY))
        flags |= os.O_DIRECTORY | os.O_NOFOLLOW
        with ExitStack() as stack:
            fd = open_directory(parent, stack, flags=flags)
            if not stat.S_ISDIR(os.fstat(fd).st_mode):
                raise SkillError("Invalid policy directory")
            try:
                os.stat(child.name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                return
    raise SkillError("Could not confirm policy absence")


def policy_file(skill: Path) -> Path | None:
    """Only a missing optional component counts as an absent policy."""
    agents = skill / "agents"
    try:
        try:
            path = resolve_plain_path(agents / "openai.yaml", skill, inspected=skill.parent)
        except _MissingComponent as missing:
            # A missing agents directory needs one fresh check of the skill,
            # not another walk to agents. A missing leaf requires checking
            # agents itself. Disappearance during final resolution is an error.
            parent = missing.component.parent
            if parent not in (skill, agents):
                raise SkillError("Invalid policy directory") from missing
            # Verify type, links and location on the same directory object.
            # For an agents parent also recheck the intermediate skill.
            if parent == agents and is_link(skill):
                raise SkillError("Unauthorized path") from missing
            _confirm_policy_absence(missing.component)
            return None
        if not stat.S_ISREG(path.stat().st_mode):
            raise SkillError("Invalid policy file")
        return path
    except (OSError, ValueError) as error:
        raise SkillError("Could not access policy file") from error


def read_text(file: Path, missing: str) -> str:
    try:
        return read_open_file(file)
    except (FileNotFoundError, NotADirectoryError) as error:
        raise SkillError(missing) from error
    except UnicodeDecodeError as error:
        raise InvalidEncoding("Could not read skill file as UTF-8") from error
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
    def open_verified(path: Path, access: int, *, pin: bool = False) -> tuple[int, FileInformation]:
        """Open the object at `path` itself, never a link target, and confirm it is no reparse
        point and sits at exactly `path`. Returns the open handle and its information."""
        share = SHARE_ALL & ~0x4 if pin else SHARE_ALL  # FILE_SHARE_DELETE
        handle = create_file(str(path), access, share, None, OPEN_EXISTING,
                             OPEN_OBJECT_ITSELF, None)
        if handle == INVALID_HANDLE:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            info = FileInformation()
            if not file_information(handle, ctypes.byref(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            # A path that changes while it is being read is unverified as well.
            if info.attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT \
                    or handle_path(handle) != extended_path(path):
                raise SkillError("Unauthorized path")
            return handle, info
        except BaseException:
            close_handle(handle)
            raise

    def identity(info: FileInformation) -> tuple[int, int]:
        return info.volume, info.index_high << 32 | info.index_low

    class VerifiedDirectory:
        """Holds a handle to a verified directory and lists through that handle, so a path
        swapped after verification can neither add entries nor change what is counted.
        Each entry is reopened by path and must be the very object the listing named."""

        def __init__(self, path: Path, expected: tuple[int, int] | None = None):
            self.handle, info = open_verified(path, LIST_DIRECTORY | READ_ATTRIBUTES | SYNCHRONIZE)
            self.path, self.identity = path, identity(info)
            if not info.attributes & stat.FILE_ATTRIBUTE_DIRECTORY \
                    or expected not in (None, self.identity):
                self.close()
                raise SkillError("Unauthorized path")

        def entries(self):
            """Yield (name, file ID) for every entry of this directory object; the ID is None
            for an entry the listing marks as a link, which is never reported."""
            buffer = ctypes.create_string_buffer(64 * 1024)
            kind = ID_BOTH_DIRECTORY_RESTART
            while directory_information(self.handle, kind, buffer, len(buffer)):
                kind, offset = ID_BOTH_DIRECTORY, 0
                while True:
                    # FILE_ID_BOTH_DIR_INFO: NextEntryOffset, FileAttributes, FileNameLength,
                    # FileId and FileName.
                    following, = struct.unpack_from("<I", buffer, offset)
                    attributes, length = struct.unpack_from("<II", buffer, offset + 56)
                    file_id, = struct.unpack_from("<Q", buffer, offset + 96)
                    name = buffer.raw[offset + 104:offset + 104 + length].decode(
                        "utf-16-le", "surrogatepass")
                    if name not in (".", ".."):
                        linked = attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                        yield name, None if linked else file_id
                    if not following:
                        break
                    offset += following
            if ctypes.get_last_error() != NO_MORE_FILES:
                raise ctypes.WinError(ctypes.get_last_error())

        def entry(self, name: str, file_id: int) -> tuple[bool, int] | None:
            """(is_directory, size) for a plain directory or single-link regular file; None
            for another kind of object. Raises SkillError unless the object at `name` is the
            one the listing named."""
            handle, info = open_verified(self.path / name, READ_ATTRIBUTES)
            close_handle(handle)
            if identity(info) != (self.identity[0], file_id):
                raise SkillError("Unauthorized path")
            if info.attributes & stat.FILE_ATTRIBUTE_DIRECTORY:
                return True, 0
            if info.links != 1:
                return None
            return False, info.size_high << 32 | info.size_low

        def child(self, name: str, file_id: int) -> "VerifiedDirectory":
            return VerifiedDirectory(self.path / name, (self.identity[0], file_id))

        def close(self):
            if self.handle is not None:
                close_handle(self.handle)
                self.handle = None
else:
    class VerifiedDirectory:
        """Holds a descriptor for the directory itself; entries are examined relative to it."""

        def __init__(self, path: Path | None = None, *, parent: int | None = None, name: str = "",
                     expected: tuple[int, int] | None = None):
            with ExitStack() as stack:
                if parent is None:
                    directory = open_directory(path, stack)
                    self.fd = os.dup(directory)
                else:
                    self.fd = os.open(name, DIRECTORY_FLAGS, dir_fd=parent)
            info = os.fstat(self.fd)
            if expected not in (None, (info.st_dev, info.st_ino)):
                self.close()
                raise SkillError("Unauthorized path")
            self.device = info.st_dev

        def entries(self):
            """Yield (name, inode) for every entry of this directory object; the inode is
            None for a symlink, which is never reported."""
            with os.scandir(self.fd) as entries:
                for entry in entries:
                    yield entry.name, None if entry.is_symlink() else entry.inode()

        def entry(self, name: str, inode: int) -> tuple[bool, int] | None:
            info = os.stat(name, dir_fd=self.fd, follow_symlinks=False)
            if (info.st_dev, info.st_ino) != (self.device, inode):
                raise SkillError("Unauthorized path")
            if stat.S_ISDIR(info.st_mode):
                return True, 0
            if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                return False, info.st_size
            return None

        def child(self, name: str, inode: int) -> "VerifiedDirectory":
            return VerifiedDirectory(parent=self.fd, name=name, expected=(self.device, inode))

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
    except (OSError, ValueError) as error:  # The skill itself was checked by find_skill.
        raise SkillError("Could not access skill") from error

    def walk(directory: VerifiedDirectory, parts: tuple[str, ...]) -> bool:
        """Return False once a budget stops the whole inventory."""
        nonlocal examined
        names = []
        entries = directory.entries()
        try:
            for name, object_id in entries:
                if examined == MAX_INVENTORY_ENTRIES:
                    result.limits.add("entries")
                    break
                examined += 1
                # load_skill already serves the root SKILL.md.
                if object_id is not None and inventory_name(name) \
                        and (parts or not is_manifest(name)):
                    names.append((name, object_id))
        except OSError:
            result.limits.add("unreadable")
            return True
        finally:
            entries.close()
        for name, object_id in sorted(names):
            try:
                kind = directory.entry(name, object_id)
            except (OSError, SkillError):  # Gone or replaced since it was listed.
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
            elif "entries" in result.limits:
                # Overflow is known. Keep verified siblings but never descend.
                continue
            elif len(path) == MAX_INVENTORY_DEPTH:
                result.limits.add("depth")
            else:
                try:
                    child = directory.child(name, object_id)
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
