import bz2
import gzip
import hashlib
import lzma
import os
import stat
import tarfile
import zipfile
import zlib
from pathlib import Path

from .model import Entry, Inventory, Limits, PackError
from .paths import PathIndex, normalize, strip_path

CHUNK = 1024 * 1024
ZIP_SUFFIXES = (".zip", ".whl", ".jar", ".war", ".apk", ".aab", ".pyz")
TAR_SUFFIXES = (".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz")


class Collector:
    def __init__(self, limits, strip, capture=None, progress=None, extra_algorithms=None, packed=None, zip_metadata=None):
        self.limits = limits
        self.strip = strip
        self.count = 0
        self.total = 0
        self.original = PathIndex()
        self.index = PathIndex() if strip else self.original
        self.files = []
        self.capture = capture
        self.progress = progress
        self.extra_algorithms = extra_algorithms or {}
        self.extra_digests = {}
        self.packed = packed
        self.zip_metadata = zip_metadata

    def member(self, raw, directory, size=0, stream=None, executable=None, packing=None):
        self.count += 1
        if self.count > self.limits.entries:
            raise PackError(f"entry limit exceeded ({self.limits.entries}) at {raw!r}")
        path = normalize(raw, directory=directory)
        if len(path) > 4096 or len(path.split("/")) > 100:
            raise PackError("member path exceeds supported length or depth")
        self.original.add(path, directory)
        name = strip_path(path, self.strip, directory=directory)
        if name is not None and self.strip:
            self.index.add(name, directory)
        if directory:
            if self.progress:
                self.notify(self.total)
            return
        if size < 0 or size > self.limits.file_bytes:
            raise PackError(f"file byte limit exceeded: {path!r}")
        if self.total + size > self.limits.total_bytes:
            raise PackError(f"expanded byte limit exceeded ({self.limits.total_bytes} bytes) at {path!r}")
        captured = self.capture.reserve(path, size) if self.capture else None
        digest = hashlib.sha256()
        algorithm = self.extra_algorithms.get(path)
        extra = hashlib.new(algorithm) if algorithm else None
        remaining = size
        while remaining:
            chunk = stream.read(min(CHUNK, remaining))
            if not chunk:
                raise PackError(f"incomplete file: {path!r}")
            digest.update(chunk)
            if extra is not None:
                extra.update(chunk)
            if captured is not None:
                captured.extend(chunk)
            remaining -= len(chunk)
            if self.progress:
                self.notify(self.total + size - remaining)
        if stream.read(1):
            raise PackError(f"file size changed or exceeds declaration: {path!r}")
        self.total += size
        if extra is not None:
            self.extra_digests[path] = extra.digest()
        self.files.append(Entry(name, size, digest.hexdigest(), executable))
        if self.packed is not None:
            self.packed[name] = packing
        if self.progress:
            self.notify(self.total)

    def notify(self, expanded):
        if self.progress:
            self.progress(self.count, expanded)

    def inventory(self, name, kind, archive_bytes=None):
        if self.progress:
            self.progress(self.count, self.total, finished=True)
        return Inventory(
            name, kind, archive_bytes, tuple(sorted(self.files, key=lambda item: item.path))
        )


def same_file(before, after):
    if not stat.S_ISREG(before.st_mode) or not stat.S_ISREG(after.st_mode):
        return False
    if getattr(after, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
        return False
    if before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns:
        return False
    if os.name != "nt" or (before.st_ino and after.st_ino and before.st_dev and after.st_dev):
        return os.path.samestat(before, after)
    return True


# Use descriptor-relative traversal where the OS exposes all required operations.
DIR_FD_SCAN = (
    hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY")
    and os.open in os.supports_dir_fd and os.stat in os.supports_dir_fd
    and os.scandir in os.supports_fd and os.stat in os.supports_follow_symlinks
)


def real_directory(info):
    return stat.S_ISDIR(info.st_mode) and not (
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def same_directory(before, after):
    if not real_directory(before) or not real_directory(after):
        return False
    if os.name != "nt" or (before.st_ino and after.st_ino and before.st_dev and after.st_dev):
        return os.path.samestat(before, after)
    # Some Windows filesystems cannot supply a meaningful file ID.
    return before.st_ctime_ns == after.st_ctime_ns


def directory_inventory(root, collector, root_info):
    file_flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    file_flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)

    def walk(current, before, prefix="", fd=None):
        def current_info():
            return os.fstat(fd) if fd is not None else os.lstat(current)

        def child_info(name):
            if fd is not None:
                return os.stat(name, dir_fd=fd, follow_symlinks=False)
            return os.lstat(current / name)

        def unchanged():
            if not same_directory(before, current_info()):
                raise PackError(f"directory changed during scan: {prefix or '.'!r}")

        unchanged()
        with os.scandir(fd if fd is not None else current) as items:
            for item in items:
                unchanged()
                path = f"{prefix}{item.name}"
                info = child_info(item.name)
                if stat.S_ISLNK(info.st_mode) or (
                    getattr(info, "st_file_attributes", 0)
                    & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
                ):
                    raise PackError(f"links are unsupported: {path!r}")
                if stat.S_ISDIR(info.st_mode):
                    collector.member(path, True)
                    if fd is not None:
                        child = os.open(item.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                        try:
                            walk(None, info, path + "/", child)
                        finally:
                            os.close(child)
                    else:
                        walk(current / item.name, info, path + "/")
                    if not same_directory(info, child_info(item.name)):
                        raise PackError(f"directory changed during scan: {path!r}")
                elif stat.S_ISREG(info.st_mode):
                    opened = (os.open(item.name, file_flags, dir_fd=fd) if fd is not None
                              else os.open(current / item.name, file_flags))
                    with os.fdopen(opened, "rb") as stream:
                        actual = os.fstat(stream.fileno())
                        if not same_file(info, actual):
                            raise PackError(f"file changed during scan: {path!r}")
                        executable = bool(info.st_mode & 0o111) if os.name != "nt" else None
                        collector.member(path, False, info.st_size, stream, executable)
                        if not same_file(actual, os.fstat(stream.fileno())) or not same_file(info, child_info(item.name)):
                            raise PackError(f"file changed during scan: {path!r}")
                else:
                    raise PackError(f"unsupported file type: {path!r}")
        unchanged()

    if DIR_FD_SCAN:
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            walk(None, root_info, fd=fd)
        finally:
            os.close(fd)
    else:
        walk(root, root_info)
    if not same_directory(root_info, root.lstat()):
        raise PackError("root directory changed during scan")


def zip_inventory(path, collector, info):
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        actual = os.fstat(stream.fileno())
        if not same_file(info, actual):
            raise PackError("archive changed during open")
        with zipfile.ZipFile(stream) as archive:
            collect_zip(archive, collector)
        if not same_file(actual, os.fstat(stream.fileno())) or not same_file(info, path.lstat()):
            raise PackError("archive changed during scan")


def collect_zip(archive, collector):
    if len(archive.infolist()) > collector.limits.entries:
        raise PackError("entry limit exceeded")
    if collector.zip_metadata is not None:
        collector.zip_metadata.set_comment(archive.comment)
    for item in archive.infolist():
        raw = item.orig_filename
        mode = item.external_attr >> 16 if item.create_system == 3 else 0
        kind = stat.S_IFMT(mode)
        if kind not in (0, stat.S_IFREG, stat.S_IFDIR):
            raise PackError(f"unsupported member type: {raw!r}")
        if item.flag_bits & 1:
            raise PackError(f"encrypted member is unsupported: {raw!r}")
        if item.compress_type == zipfile.ZIP_STORED and item.compress_size != item.file_size:
            raise PackError(f"inconsistent stored member size: {raw!r}")
        if item.is_dir():
            if kind == stat.S_IFREG or item.file_size != 0:
                raise PackError(f"invalid directory metadata: {raw!r}")
            with archive.open(item) as stream:
                if stream.read(1):
                    raise PackError(f"unexpected directory data: {raw!r}")
            collector.member(raw, True)
            if collector.zip_metadata is not None:
                collector.zip_metadata.record(item, collector.strip)
            continue
        if kind == stat.S_IFDIR:
            raise PackError(f"invalid directory metadata: {raw!r}")
        executable = bool(mode & 0o111) if mode else None
        with archive.open(item) as stream:
            collector.member(raw, False, item.file_size, stream, executable,
                             (item.compress_size, item.compress_type) if collector.packed is not None else None)
        if collector.zip_metadata is not None:
            collector.zip_metadata.record(item, collector.strip)

class TarReader:
    def __init__(self, stream, maximum):
        self.stream = stream
        self.remaining = maximum

    def read(self, size):
        chunk = self.stream.read(min(size, self.remaining + 1))
        self.remaining -= len(chunk)
        if self.remaining < 0:
            raise PackError("tar decoded stream limit exceeded")
        return chunk


class BoundedTarInfo(tarfile.TarInfo):
    @classmethod
    def fromtarfile(cls, archive):
        try:
            return super().fromtarfile(archive)
        except (tarfile.InvalidHeaderError, tarfile.TruncatedHeaderError, tarfile.EmptyHeaderError) as exc:
            raise PackError(f"invalid or incomplete tar header: {exc}") from exc

    def _proc_member(self, archive):
        if self.type == tarfile.GNUTYPE_SPARSE:
            raise PackError("sparse tar members are unsupported")
        if self.type in (tarfile.GNUTYPE_LONGNAME, tarfile.GNUTYPE_LONGLINK,
                         tarfile.XHDTYPE, tarfile.XGLTYPE, tarfile.SOLARIS_XHDTYPE):
            if self.size < 0 or self.size > 64 * 1024:
                raise PackError("tar extended header exceeds 64 KiB")
        return super()._proc_member(archive)

    def _proc_gnusparse_00(self, *_args):
        raise PackError("sparse tar members are unsupported")

    def _proc_gnusparse_01(self, *_args):
        raise PackError("sparse tar members are unsupported")

    def _proc_gnusparse_10(self, *_args):
        raise PackError("sparse tar members are unsupported")


def tar_inventory(path, collector, info):
    lower = path.name.lower()
    opener = (
        gzip.GzipFile if lower.endswith((".tar.gz", ".tgz")) else
        bz2.BZ2File if lower.endswith((".tar.bz2", ".tbz2")) else
        lzma.LZMAFile if lower.endswith((".tar.xz", ".txz")) else None
    )
    maximum = collector.limits.total_bytes + collector.limits.entries * 1024 + 64 * 1024**2
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as raw:
        actual = os.fstat(raw.fileno())
        if not same_file(info, actual):
            raise PackError("archive changed during open")

        def consume(stream):
            reader = TarReader(stream, maximum)
            read_tar(reader, collector)
            # TAR may end before the compression trailer. Read through EOF within
            # the same decoded-byte budget so the decoder can validate its trailer.
            while reader.read(CHUNK):
                pass

        if opener is gzip.GzipFile:
            with opener(fileobj=raw, mode="rb") as stream:
                consume(stream)
        elif opener is not None:
            with opener(raw, "rb") as stream:
                consume(stream)
        else:
            consume(raw)
        if not same_file(actual, os.fstat(raw.fileno())) or not same_file(info, path.lstat()):
            raise PackError("archive changed during scan")


def read_tar(reader, collector):
    with tarfile.open(fileobj=reader, mode="r|", tarinfo=BoundedTarInfo) as archive:
        for item in archive:
            if item.isdir():
                collector.member(item.name, True)
            elif item.isfile() and not item.issparse():
                with archive.extractfile(item) as stream:
                    collector.member(item.name, False, item.size, stream, bool(item.mode & 0o111))
            else:
                raise PackError(f"unsupported member type: {item.name!r}")


def scan(source, *, limits=Limits(), strip=0, capture=None, progress=None, packed=None, zip_metadata=None):
    if strip < 0 or strip > 100:
        raise PackError("strip-components must be between 0 and 100")
    if any(value <= 0 for value in (limits.entries, limits.file_bytes, limits.total_bytes, limits.archive_bytes)):
        raise PackError("scan limits must be positive")
    path = Path(source)
    collector = Collector(limits, strip, capture, progress, packed=packed, zip_metadata=zip_metadata)
    try:
        info = path.lstat()
        if path.is_symlink() or (
            getattr(info, "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        ):
            raise PackError("input must not be a link")
        if (packed is not None or zip_metadata is not None) and (not stat.S_ISREG(info.st_mode) or not path.name.lower().endswith(ZIP_SUFFIXES)):
            raise PackError("ZIP metadata and compression checks require a ZIP archive")
        if stat.S_ISDIR(info.st_mode):
            directory_inventory(path, collector, info)
            return collector.inventory(path.resolve().name or ".", "directory")
        if not stat.S_ISREG(info.st_mode):
            raise PackError("input must be a directory or regular archive file")
        size = info.st_size
        if size > limits.archive_bytes:
            raise PackError("archive byte limit exceeded")
        lower = path.name.lower()
        if lower.endswith(ZIP_SUFFIXES):
            zip_inventory(path, collector, info)
            kind = "zip"
        elif lower.endswith(TAR_SUFFIXES):
            tar_inventory(path, collector, info)
            kind = "tar"
        else:
            raise PackError("unsupported archive extension")
        return collector.inventory(path.name, kind, size)
    except PackError:
        raise
    except (OSError, EOFError, ValueError, RuntimeError, OverflowError, zlib.error, lzma.LZMAError, zipfile.BadZipFile, tarfile.TarError) as exc:
        raise PackError(f"unable to inspect {path.name!r}: {exc}") from exc
