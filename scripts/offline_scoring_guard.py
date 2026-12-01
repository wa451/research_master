"""Process-local guard for offline scoring of previously generated artifacts.

Install before importing a scorer. This guard is deliberately independent of
the evaluation definitions: it does not decide whether inputs are valid or
whether an output is a formal research result.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys


def audit_guard(output_directory: Path):
    """Return an audit hook allowing filesystem mutations only below output_directory."""
    destination = Path(output_directory).resolve()

    def check(path):
        if not isinstance(path, (str, bytes, os.PathLike)):
            raise RuntimeError("offline scoring rejects writes through file descriptors")
        resolved = Path(os.fsdecode(path)).resolve()
        if resolved != destination and destination not in resolved.parents:
            raise RuntimeError(f"offline scoring rejects filesystem mutation outside destination: {resolved}")

    def guard(event, args):
        if event in {"socket.__new__", "socket.connect", "socket.connect_ex", "socket.getaddrinfo",
                     "socket.gethostbyname", "socket.getnameinfo", "socket.bind", "socket.sendto",
                     "socket.sendmsg", "subprocess.Popen", "os.system", "os.posix_spawn", "os.spawn",
                     "os.fork", "os.exec"}:
            raise RuntimeError(f"offline scoring rejects {event}")
        if event == "open":
            mode, flags = args[1], args[2]
            if ((isinstance(mode, str) and any(c in mode for c in "wax+")) or
                    (isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))):
                check(args[0])
        elif event in {"os.remove", "os.rmdir", "os.mkdir", "os.chmod", "os.chown", "os.utime", "os.truncate"}:
            # dir_fd paths are relative to an arbitrary open directory, not cwd.
            if event in {"os.remove", "os.rmdir", "os.mkdir", "os.chmod", "os.chown", "os.utime"}:
                dir_fd = args[-1]
                if isinstance(dir_fd, int) and dir_fd >= 0:
                    raise RuntimeError("offline scoring rejects dir_fd mutations")
            check(args[0])
        elif event in {"os.rename", "os.link", "os.symlink"}:
            # Refuse links entirely: link targets can bypass destination isolation.
            if event != "os.rename":
                raise RuntimeError(f"offline scoring rejects {event}")
            if any(isinstance(fd, int) and fd >= 0 for fd in args[2:]):
                raise RuntimeError("offline scoring rejects dir_fd mutations")
            check(args[0])
            check(args[1])

    return guard


def install(output_directory: Path):
    """Permanently enforce the guard for the current Python process."""
    sys.dont_write_bytecode = True
    os.environ["BPM_ALLOW_EXTERNAL_API"] = "0"
    os.environ["AWS_EC2_METADATA_DISABLED"] = "true"
    sys.addaudithook(audit_guard(output_directory))
