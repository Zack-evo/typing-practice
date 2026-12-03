"""Portable path resolution for the typing-practice engines.

Nothing here is tied to one person's home directory, so the repository can be
cloned and used anywhere:

- data    the clone's data/ directory, else $XDG_DATA_HOME/<app>
- state   $XDG_STATE_HOME/<app>      (coverage ledger, sessions)
- cache   $XDG_CACHE_HOME/<app>      (the scratch file the typing tutor reads)

Each can be overridden by environment variable, and a git-ignored
local_config.py beside this file can pin any location for one machine without
touching published code.
"""
from __future__ import annotations

import os
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent

try:  # optional, git-ignored, per machine
    import local_config as _local
except ImportError:  # a fresh clone has none, which is the normal case
    _local = None


def _pinned(name):
    """A path from local_config.py, or None if it is not set."""
    value = getattr(_local, name, None) if _local else None
    return Path(value).expanduser() if value else None


def _xdg(env_var: str, fallback: Path) -> Path:
    value = os.environ.get(env_var)
    return Path(value).expanduser() if value else fallback


def _env_override(app: str, suffix: str):
    """e.g. GRE_ISSUE_PRACTICE_DATA for app 'gre-issue-practice', suffix 'DATA'."""
    value = os.environ.get(app.upper().replace("-", "_") + "_" + suffix)
    return Path(value).expanduser() if value else None


def data_dir(app: str, pin: str = "DATA_DIR") -> Path:
    """Where the generated databases live.

    Order: local_config, then $<APP>_DATA, then the clone's data/ directory,
    then the XDG data dir. The clone wins over XDG so a checkout is
    self-contained when the databases have been built into it.
    """
    return (
        _pinned(pin)
        or _env_override(app, "DATA")
        or (REPO_DIR / "data" if (REPO_DIR / "data").is_dir() else None)
        or _xdg("XDG_DATA_HOME", Path.home() / ".local" / "share") / app
    )


def state_dir(app: str, pin: str = "STATE_DIR") -> Path:
    """Coverage ledgers and session pointers. Disposable, but worth keeping."""
    return _pinned(pin) or _xdg(
        "XDG_STATE_HOME", Path.home() / ".local" / "state"
    ) / app


def cache_dir(app: str, pin: str = "CACHE_DIR") -> Path:
    """The scratch file the typing tutor reads. Safe to delete any time."""
    return _pinned(pin) or _xdg(
        "XDG_CACHE_HOME", Path.home() / ".cache"
    ) / app


def source_dir(pin: str, env_var: str, description: str) -> Path:
    """A directory of source PDFs, which only `build` needs.

    There is no sensible default: the material is the user's own collection.
    Callers get a Path that may not exist, and should fail with a message that
    names the variable rather than a stack trace.
    """
    value = _pinned(pin) or os.environ.get(env_var)
    if not value:
        raise SystemExit(
            f"no source directory configured for {description}.\n"
            f"Set {env_var}, or define {pin} in local_config.py beside paths.py."
        )
    return Path(value).expanduser()


def ensure(path: Path) -> Path:
    """Create the parent directory, return the path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def ensure_dir(path: Path) -> Path:
    """Create the directory itself, return it."""
    path.mkdir(parents=True, exist_ok=True)
    return path


def optional_file(pin: str, env_var: str, default: Path) -> Path:
    """A file that may not exist yet, e.g. a source PDF for `build`."""
    value = _pinned(pin) or os.environ.get(env_var)
    return Path(value).expanduser() if value else default


def report_dir(app: str, pin: str = "REPORT_DIR") -> Path:
    """Generated reports. Output rather than state, so it follows XDG data."""
    return _pinned(pin) or _xdg(
        "XDG_DATA_HOME", Path.home() / ".local" / "share"
    ) / app / "reports"
