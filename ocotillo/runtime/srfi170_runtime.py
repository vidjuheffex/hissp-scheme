"""POSIX primitives for SRFI 170, including hosts with a virtual filesystem."""

from __future__ import annotations

import errno
import io
import os
import secrets
import shutil
import stat
import sys
import tempfile
import threading
import time
import weakref
from collections import UserString
from dataclasses import dataclass
from operator import attrgetter

from ocotillo.runtime.pairs import py_to_list

from ocotillo.runtime.control_runtime import (
    GUARD_NO_MATCH,
    Parameter,
    Values,
    guard_,
)
from ocotillo.runtime.ports import EOF, port_q
from ocotillo.runtime.symbols import string_to_symbol


def _unavailable(operation):
    raise OSError(errno.ENOSYS, f"{operation} is unavailable on this platform")


def _os_function(name):
    """Bind a platform-dependent function without making the import platform-dependent."""
    if hasattr(os, name):
        return getattr(os, name)

    def unavailable(*args):
        _unavailable(name)

    return unavailable


def _string(value):
    if type(value) is str:
        return value
    if not isinstance(value, UserString):
        raise TypeError("expected a Scheme string")
    return str(value)


def _integer(value):
    if type(value) is not int:
        raise TypeError("expected an exact integer")
    return value


def posix_error_q(obj):
    return isinstance(obj, OSError) and obj.errno is not None


def posix_error_name(error):
    if not posix_error_q(error):
        raise TypeError("expected a POSIX error")
    return string_to_symbol(errno.errorcode.get(error.errno, f"E{error.errno}"))


def posix_error_message(error):
    if not posix_error_q(error):
        raise TypeError("expected a POSIX error")
    return error.strerror or os.strerror(error.errno)


# Keep the Scheme port and buffering constants independent of OS flag values.
binary_input, textual_input, binary_output, textual_output, binary_input_output = range(
    5
)
buffer_none, buffer_block, buffer_line = range(3)
open_append = os.O_APPEND
open_create = os.O_CREAT
open_exclusive = os.O_EXCL
open_truncate = os.O_TRUNC
# Preserve nofollow requests on a platform lacking O_NOFOLLOW so they fail closed.
open_nofollow = getattr(os, "O_NOFOLLOW", 1 << 32)
_port_modes = {
    binary_input: ("rb", os.O_RDONLY),
    textual_input: ("r", os.O_RDONLY),
    binary_output: ("wb", os.O_WRONLY),
    textual_output: ("w", os.O_WRONLY),
    binary_input_output: ("r+b", os.O_RDWR),
}


class _LineWriter:
    """Honor binary line buffering when a write includes a newline byte."""

    def write(self, data):
        count = super().write(data)
        if b"\n" in data[:count]:
            self.flush()
        return count


class _LineBufferedWriter(_LineWriter, io.BufferedWriter):
    pass


class _LineBufferedRandom(_LineWriter, io.BufferedRandom):
    pass


class _DuplexPort(io.BufferedRWPair):
    """A buffered bidirectional port on a nonseekable descriptor."""

    def __init__(self, raw, buffering):
        self.owner = raw
        self.line_buffered = buffering == buffer_line
        # Read and write independently on full-duplex sockets and FIFOs.
        # The shared descriptor belongs exclusively to the original stream.
        read = io.FileIO(raw.fileno(), "rb", closefd=False)
        write = io.FileIO(raw.fileno(), "wb", closefd=False)
        super().__init__(read, write)

    def fileno(self):
        return self.owner.fileno()

    def write(self, data):
        count = super().write(data)
        if self.line_buffered and b"\n" in data[:count]:
            self.flush()
        return count

    def close(self):
        try:
            super().close()
        finally:
            self.owner.close()


def _wrap_port(raw, kind, buffering):
    """Take ownership of the raw stream and close it if wrapping fails."""
    mode, _ = _port_modes[kind]
    try:
        if buffering == buffer_none:
            return raw if "b" in mode else io.TextIOWrapper(raw, write_through=True)
        if kind == binary_input_output:
            if not raw.seekable():
                return _DuplexPort(raw, buffering)
            cls = _LineBufferedRandom if buffering == buffer_line else io.BufferedRandom
            return cls(raw)
        if kind in (binary_input, textual_input):
            stream = io.BufferedReader(raw)
        else:
            cls = (
                _LineBufferedWriter
                if buffering == buffer_line and kind == binary_output
                else io.BufferedWriter
            )
            stream = cls(raw)
        if "b" in mode:
            return stream
        return io.TextIOWrapper(stream, line_buffering=buffering == buffer_line)
    except BaseException:
        raw.close()
        raise


def _port_options(kind, buffering):
    if type(kind) is not int or kind not in _port_modes:
        raise ValueError("unknown POSIX port type")
    if type(buffering) is not int or buffering not in (
        buffer_none,
        buffer_block,
        buffer_line,
    ):
        raise ValueError("unknown POSIX buffer mode")


def open_file(path, kind, flags, permissions=0o666, buffering=buffer_block):
    _port_options(kind, buffering)
    _integer(flags)
    _integer(permissions)
    if flags & open_nofollow and not hasattr(os, "O_NOFOLLOW"):
        _unavailable("open/nofollow")
    mode, access = _port_modes[kind]

    def opener(path, _default_flags):
        return os.open(path, flags | access | getattr(os, "O_BINARY", 0), permissions)

    raw = io.FileIO(_string(path), mode, opener=opener)
    port = _wrap_port(raw, kind, buffering)
    with _fd_lock:
        _fd_ports[port.fileno()] = port
    return port


_fd_ports = weakref.WeakValueDictionary()
_fd_lock = threading.Lock()


def fd_to_port(fd, kind, buffering=buffer_block):
    _port_options(kind, buffering)
    if type(fd) is not int:
        raise TypeError("fd->port requires a file descriptor")
    mode, _ = _port_modes[kind]
    with _fd_lock:
        previous = _fd_ports.get(fd)
        if previous is not None and not previous.closed:
            raise OSError(errno.EBUSY, "descriptor already belongs to a port")
        port = _wrap_port(io.FileIO(fd, mode), kind, buffering)
        _fd_ports[fd] = port
        return port


def create_directory(path, permissions=0o775):
    os.mkdir(_string(path), _integer(permissions))


def create_fifo(path, permissions=0o664):
    _os_function("mkfifo")(_string(path), _integer(permissions))


def create_hard_link(old_path, new_path):
    _os_function("link")(_string(old_path), _string(new_path))


def create_symlink(old_path, new_path):
    _os_function("symlink")(_string(old_path), _string(new_path))


def read_symlink(path):
    return _os_function("readlink")(_string(path))


def rename_file(old_path, new_path):
    os.replace(_string(old_path), _string(new_path))


def delete_directory(path):
    os.rmdir(_string(path))


owner_unchanged = group_unchanged = -1


def set_file_owner(path, uid, gid):
    _os_function("chown")(_string(path), _integer(uid), _integer(gid))


def set_file_mode(path, bits):
    os.chmod(_string(path), _integer(bits))


def _path_or_fd(value):
    return value.fileno() if port_q(value) else _string(value)


def truncate_file(value, length):
    _integer(length)
    if port_q(value):
        value.flush()
        _os_function("ftruncate")(value.fileno(), length)
    else:
        _os_function("truncate")(_string(value), length)


def file_info(value, follow):
    if port_q(value):
        return os.fstat(value.fileno())
    return os.stat(_string(value), follow_symlinks=follow is not False)


def file_info_q(value):
    return isinstance(value, os.stat_result)


file_info_device = attrgetter("st_dev")
file_info_inode = attrgetter("st_ino")
file_info_mode = attrgetter("st_mode")
file_info_nlinks = attrgetter("st_nlink")
file_info_uid = attrgetter("st_uid")
file_info_gid = attrgetter("st_gid")
file_info_size = attrgetter("st_size")


def file_info_rdev(info):
    return getattr(info, "st_rdev", 0)


def file_info_blksize(info):
    return getattr(info, "st_blksize", 0)


def file_info_blocks(info):
    return getattr(info, "st_blocks", 0)


def file_info_device_q(info):
    return stat.S_ISCHR(info.st_mode) or stat.S_ISBLK(info.st_mode)


time_utc = string_to_symbol("time-utc")
time_monotonic = string_to_symbol("time-monotonic")
time_now = object()
time_unchanged = object()
_NS_PER_SECOND = 1_000_000_000


@dataclass(frozen=True)
class PosixTime:
    """A SRFI 19 clock type, integral seconds and nanoseconds within the second."""

    type: object
    second: int
    nanosecond: int


def _time(clock, nanoseconds):
    second, nanosecond = divmod(nanoseconds, _NS_PER_SECOND)
    return PosixTime(clock, second, nanosecond)


def posix_time():
    return _time(time_utc, time.time_ns())


def monotonic_time():
    return _time(time_monotonic, time.monotonic_ns())


def file_info_atime(info):
    return _time(time_utc, info.st_atime_ns)


def file_info_mtime(info):
    return _time(time_utc, info.st_mtime_ns)


def file_info_ctime(info):
    return _time(time_utc, info.st_ctime_ns)


def _utc_nanoseconds(value):
    if not isinstance(value, PosixTime) or value.type is not time_utc:
        raise TypeError("set-file-times requires a UTC time object")
    return value.second * _NS_PER_SECOND + value.nanosecond


def _set_times_with_omit(path, times):
    """Set a timestamp without racing concurrent updates to the unchanged one.

    Python's os.utime does not expose UTIME_OMIT. The native ABI here covers
    64-bit Linux and Darwin. Other hosts use os.utime and their stat precision.
    """
    if sys.platform not in ("linux", "darwin") or sys.maxsize <= 2**32:
        return False
    try:
        import ctypes
    except ImportError:
        return False

    libc = ctypes.CDLL(None, use_errno=True)
    if not hasattr(libc, "utimensat"):
        return False
    if sys.platform == "darwin":
        cwd, now, omit = -2, -1, -2
    else:
        cwd, now, omit = -100, (1 << 30) - 1, (1 << 30) - 2
    # struct timespec consists of two long integers on both supported ABIs.
    timespec = ctypes.c_long * 2
    timestamps = (timespec * 2)()
    for i, value in enumerate(times):
        if value is time_unchanged:
            timestamps[i][1] = omit
        elif value is time_now:
            timestamps[i][1] = now
        else:
            timestamps[i][:] = divmod(_utc_nanoseconds(value), _NS_PER_SECOND)
    encoded = os.fsencode(path)
    if b"\0" in encoded:
        raise ValueError("embedded null byte in path")
    if libc.utimensat(cwd, encoded, timestamps, 0) == -1:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), path)
    return True


def set_file_times(path, *times):
    path = _string(path)
    if not times or (len(times) == 2 and all(t is time_now for t in times)):
        os.utime(path)
        return
    if len(times) != 2:
        raise TypeError("set-file-times expects both access and modification time")
    if time_unchanged in times and _set_times_with_omit(path, times):
        return
    saved = os.stat(path) if time_unchanged in times else None
    now = time.time_ns()
    nanos = []
    for value, field in zip(times, ("st_atime_ns", "st_mtime_ns")):
        if value is time_unchanged:
            nanos.append(getattr(saved, field))
        elif value is time_now:
            nanos.append(now)
        else:
            nanos.append(_utc_nanoseconds(value))
    os.utime(path, ns=tuple(nanos))


class Directory:
    """An open, single-pass directory stream with optional hidden entries."""

    def __init__(self, path, dotfiles=False):
        self.entries = os.scandir(_string(path))
        self.dotfiles = dotfiles is not False
        self.closed = False

    def read(self):
        if self.closed:
            raise OSError(errno.EBADF, "directory stream is closed")
        for entry in self.entries:
            if self.dotfiles or not entry.name.startswith("."):
                return entry.name
        return EOF

    def close(self):
        if self.closed:
            raise OSError(errno.EBADF, "directory stream is closed")
        self.entries.close()
        self.closed = True


def directory_files(path, dotfiles=False):
    with os.scandir(_string(path)) as entries:
        return py_to_list(
            entry.name
            for entry in entries
            if dotfiles is not False or not entry.name.startswith(".")
        )


def make_directory_files_generator(path, dotfiles=False):
    return Directory(path, dotfiles).read


def real_path(path):
    return os.path.realpath(_string(path), strict=True)


def file_space(value):
    path = _path_or_fd(value)
    if isinstance(path, int):
        info = _os_function("fstatvfs")(path)
        return info.f_bavail * info.f_frsize
    path = os.path.abspath(path)
    if not hasattr(shutil, "disk_usage"):
        _unavailable("file-space")
    try:
        return shutil.disk_usage(path).free
    except FileNotFoundError:
        return shutil.disk_usage(os.path.dirname(path)).free


def _default_prefix():
    directory = (
        tempfile.gettempdir() if os.name == "nt" else os.environ.get("TMPDIR", "/tmp")
    )
    return os.path.join(directory, str(os.getpid()))


temp_file_prefix = Parameter(_default_prefix(), _string)


def create_temp_file(prefix=None):
    prefix = temp_file_prefix() if prefix is None else _string(prefix)
    directory, base = os.path.split(prefix)
    fd, path = tempfile.mkstemp(dir=directory or ".", prefix=base)
    os.close(fd)
    return os.path.join(directory, os.path.basename(path))


def call_with_temporary_filename(maker, prefix=None):
    prefix = temp_file_prefix() if prefix is None else _string(prefix)

    def collision(error):
        return False if isinstance(error, FileExistsError) else GUARD_NO_MATCH

    for _ in range(256):
        path = prefix + secrets.token_hex(8)
        result = guard_(collision, lambda: maker(path))
        if isinstance(result, Values):
            if not result.items:
                raise ValueError(
                    "temporary filename maker must return at least one value"
                )
            first = result.items[0]
        else:
            first = result
        if first is not False:
            return result
    raise FileExistsError(errno.EEXIST, "temporary filename attempts exhausted", prefix)


_umask_lock = threading.Lock()


def umask():
    # Linux exposes the mask without changing any process state.
    if sys.platform.startswith("linux"):
        try:
            with open("/proc/self/status", encoding="ascii") as status:
                for line in status:
                    if line.startswith("Umask:"):
                        return int(line.split()[1], 8)
        except OSError:
            pass
    # POSIX only specifies a setter. Never relax permissions while querying.
    with _umask_lock:
        previous = _os_function("umask")(0o777)
        os.umask(previous)
        return previous


def set_umask(value):
    with _umask_lock:
        _os_function("umask")(_integer(value))


current_directory = os.getcwd


def set_current_directory(path):
    os.chdir(_string(path))


pid = os.getpid
user_uid = _os_function("getuid")
user_gid = _os_function("getgid")
user_effective_uid = _os_function("geteuid")
user_effective_gid = _os_function("getegid")


def nice(delta=1):
    return _os_function("nice")(_integer(delta))


def user_supplementary_gids():
    return py_to_list(_os_function("getgroups")())


try:
    import pwd
except ImportError:
    pwd = None

try:
    import grp
except ImportError:
    grp = None


def user_info(key):
    if pwd is None:
        _unavailable("user-info")
    try:
        return pwd.getpwuid(key) if type(key) is int else pwd.getpwnam(_string(key))
    except (KeyError, OverflowError):
        return False


def user_info_q(obj):
    return pwd is not None and isinstance(obj, pwd.struct_passwd)


user_info_name = attrgetter("pw_name")
user_info_uid = attrgetter("pw_uid")
user_info_gid = attrgetter("pw_gid")
user_info_home_dir = attrgetter("pw_dir")
user_info_shell = attrgetter("pw_shell")
user_info_full_name = attrgetter("pw_gecos")


def user_info_parsed_full_name(user):
    name = user.pw_name
    if name and "a" <= name[0] <= "z":
        name = name[0].upper() + name[1:]
    fields = user.pw_gecos.split(",")
    fields[0] = fields[0].replace("&", name)
    return py_to_list(fields)


def group_info(key):
    if grp is None:
        _unavailable("group-info")
    try:
        return grp.getgrgid(key) if type(key) is int else grp.getgrnam(_string(key))
    except (KeyError, OverflowError):
        return False


def group_info_q(obj):
    return grp is not None and isinstance(obj, grp.struct_group)


group_info_name = attrgetter("gr_name")
group_info_gid = attrgetter("gr_gid")


_environment_lock = threading.Lock()


def _environment_name(name):
    name = _string(name)
    if not name or "=" in name or "\0" in name:
        raise OSError(errno.EINVAL, "invalid environment variable name")
    return name


def set_environment_variable(name, value):
    name = _environment_name(name)
    value = _string(value)
    if "\0" in value:
        raise OSError(errno.EINVAL, "invalid environment variable value")
    with _environment_lock:
        os.environ[name] = value


def delete_environment_variable(name):
    with _environment_lock:
        os.environ.pop(_environment_name(name), None)


def terminal_q(port):
    if not port_q(port):
        raise TypeError("terminal? requires a port")
    return port.isatty()
