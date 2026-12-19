"""Find export files in folders and zip archives, without extracting anything to disk."""

from __future__ import annotations

import os
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Callable, Iterator

from .errors import InputError

INTERESTING = (".json", ".csv", ".html", ".htm", ".xml")
MAX_FILES = 20000


@dataclass(frozen=True)
class FileRef:
    name: str  # shown to the user: "takeout-001.zip › Takeout/YouTube…/watch-history.json"
    suffix: str  # lower-case extension, e.g. ".json"
    size: int
    opener: Callable[[], IO[bytes]]

    def open(self) -> IO[bytes]:
        return self.opener()

    def peek(self, n: int = 65536) -> bytes:
        with self.open() as fh:
            return fh.read(n)


def _zip_members(path: Path) -> Iterator[FileRef]:
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise InputError(f"{path.name} is not a readable zip file ({e}).") from e
    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
    for info in infos:
        member = info.filename
        base = member.rsplit("/", 1)[-1]
        if base.startswith(".") or "__MACOSX/" in member:
            continue
        suffix = os.path.splitext(base)[1].lower()
        if suffix not in INTERESTING:
            continue

        def opener(p=path, m=member):
            z = zipfile.ZipFile(p)
            fh = z.open(m)
            # Close the archive together with the member.
            orig_close = fh.close

            def close():
                orig_close()
                z.close()

            fh.close = close  # type: ignore[method-assign]
            return fh

        yield FileRef(f"{path.name} › {member}", suffix, info.file_size, opener)


def iter_files(paths: list[str]) -> Iterator[FileRef]:
    """Yield every candidate file under the given files, folders and zip archives."""
    if not paths:
        raise InputError("Give at least one path: an export folder, a zip file or a single file.")
    seen: set[str] = set()
    count = 0
    for raw in paths:
        p = Path(os.path.expanduser(str(raw))).resolve()
        if not p.exists():
            raise InputError(f"Path not found: {raw}")
        targets: list[Path]
        if p.is_dir():
            targets = []
            for root, dirs, files in os.walk(p):
                dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d != "__MACOSX")
                for f in sorted(files):
                    if not f.startswith("."):
                        targets.append(Path(root) / f)
        else:
            targets = [p]
        for t in targets:
            key = str(t)
            if key in seen:
                continue
            seen.add(key)
            suffix = t.suffix.lower()
            if suffix == ".zip":
                for ref in _zip_members(t):
                    count += 1
                    if count > MAX_FILES:
                        raise InputError(f"More than {MAX_FILES} files found; point at the export folders only.")
                    yield ref
            elif suffix in INTERESTING:
                count += 1
                if count > MAX_FILES:
                    raise InputError(f"More than {MAX_FILES} files found; point at the export folders only.")
                display = t.relative_to(p).as_posix() if p.is_dir() else t.name
                yield FileRef(display, suffix, t.stat().st_size, lambda t=t: open(t, "rb"))


def fingerprint(paths: list[str]) -> tuple:
    """A cheap key that changes when any input file changes (for caching parsed data)."""
    parts = []
    for raw in paths:
        p = Path(os.path.expanduser(str(raw))).resolve()
        if p.is_dir():
            for root, dirs, files in os.walk(p):
                dirs.sort()
                for f in sorted(files):
                    try:
                        st = (Path(root) / f).stat()
                    except OSError:
                        continue
                    parts.append((os.path.join(root, f), st.st_size, st.st_mtime_ns))
        elif p.exists():
            st = p.stat()
            parts.append((str(p), st.st_size, st.st_mtime_ns))
        else:
            parts.append((str(p), None, None))
    return tuple(parts)
